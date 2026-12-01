"""Suivi automatique : vérifie périodiquement les séries suivies, une à la fois, via l'actualisation habituelle.

Le planificateur ne contourne aucun garde-fou : il passe par `refresh.start_refresh` (une seule actualisation à la fois,
délai après échecs). Un refus (actualisation manuelle en cours, délai d'attente) n'est pas un échec : on réessaie plus tard.
Les chapitres ajoutés sont détectés et signalés par `library.save_series` (événement `series.new_chapters`).
"""

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bunko import db
from bunko.contracts import EventType, FollowIn, FollowSettingsIn, JobIn, RefreshStatus
from bunko.contracts.limits import FOLLOW_INTERVAL_HOURS, FOLLOW_MAX_CHAPTERS
from bunko.db import connect
from bunko.errors import ConflictError, CooldownError, InvalidInputError, NotFoundError
from bunko.events import bus
from bunko.services import jobs as jobs_service
from bunko.services import refresh as refresh_service
from bunko.services.library import canon

log = logging.getLogger(__name__)

TICK = 60.0  # secondes entre deux examens de la liste des séries suivies
STARTUP_DELAY = 30.0  # laisse le serveur démarrer avant la première vérification
SPACING = 120.0  # pause entre deux séries : le navigateur hors écran est lourd
POLL = 1.0
MAX_FAILURES = 3  # échecs consécutifs avant d'abandonner jusqu'au prochain cycle
BACKOFF = 300.0  # premier délai de réessai après un échec, doublé à chaque échec
MIN_INTERVAL_HOURS, MAX_INTERVAL_HOURS = float(FOLLOW_INTERVAL_HOURS.min), float(FOLLOW_INTERVAL_HOURS.max)
DEFAULT_INTERVAL_HOURS = float(FOLLOW_INTERVAL_HOURS.default)
DEFAULT_MAX_CHAPTERS = FOLLOW_MAX_CHAPTERS.default  # au-delà, rien n'est téléchargé tout seul (liste republiée…)
MIN_MAX_CHAPTERS, MAX_MAX_CHAPTERS = FOLLOW_MAX_CHAPTERS.min, FOLLOW_MAX_CHAPTERS.max
ALERT_AFTER_CYCLES = 2  # cycles de vérification abandonnés de suite avant d'alerter
NOTES: dict[str, str] = {}  # dernière issue du téléchargement automatique, par série


@dataclass(frozen=True)
class FollowConfig:
    enabled: bool
    interval: float  # secondes entre deux vérifications d'une même série
    quiet: tuple[int, int] | None  # heures calmes (début inclus, fin exclue), ex. (23, 7)
    max_chapters: int = DEFAULT_MAX_CHAPTERS  # plafond du téléchargement automatique, par actualisation


def parse_quiet(value: str | None) -> tuple[int, int] | None:
    """« 23-7 » → (23, 7) ; toute valeur absente ou invalide désactive les heures calmes."""
    try:
        start, end = (int(x) for x in (value or '').split('-'))
    except ValueError:
        return None
    if not (0 <= start <= 23 and 0 <= end <= 23) or start == end:
        return None
    return start, end


def in_quiet(hour: int, quiet: tuple[int, int] | None) -> bool:
    if quiet is None:
        return False
    start, end = quiet
    return start <= hour < end if start < end else hour >= start or hour < end


def load_config() -> FollowConfig:
    with connect() as c:
        settings = {r['key']: r['value'] for r in db.list_settings(c)}
    try:
        hours = float(settings.get('follow_interval', DEFAULT_INTERVAL_HOURS))
    except ValueError:
        hours = DEFAULT_INTERVAL_HOURS
    hours = min(max(hours, MIN_INTERVAL_HOURS), MAX_INTERVAL_HOURS)
    try:
        cap = int(settings.get('follow_max_chapters', DEFAULT_MAX_CHAPTERS))
    except ValueError:
        cap = DEFAULT_MAX_CHAPTERS
    return FollowConfig(
        enabled=settings.get('follow_enabled', '1') != '0',
        interval=hours * 3600,
        quiet=parse_quiet(settings.get('follow_quiet')),
        max_chapters=min(max(cap, MIN_MAX_CHAPTERS), MAX_MAX_CHAPTERS),
    )


def pick_due(rows: list[Any], now: float, interval: float, retry_at: dict[str, float]) -> Any | None:
    """Première série suivie dont la vérification est due (rows est trié : la moins récemment vérifiée d'abord)."""
    for row in rows:
        if now < retry_at.get(row['url'], 0.0):
            continue
        if row['last_check'] is None or now - row['last_check'] >= interval:
            return row
    return None


class Scheduler:
    def __init__(self, tick: float = TICK, startup_delay: float = STARTUP_DELAY, spacing: float = SPACING, poll: float = POLL):
        self.tick, self.startup_delay, self.spacing, self.poll = tick, startup_delay, spacing, poll
        self.stopping = threading.Event()
        self.wake = threading.Event()  # réveille la boucle sans attendre le prochain examen
        self.forced = False  # vérification immédiate demandée : ignore l'intervalle et les heures calmes
        self.thread: threading.Thread | None = None
        self.failures: dict[str, int] = {}
        self.abandoned: dict[str, int] = {}  # cycles abandonnés de suite, par série
        self.alerts: dict[str, str] = {}  # série → message tant que la vérification échoue
        self.retry_at: dict[str, float] = {}
        self.next_at = 0.0
        self.clock = time.time  # remplaçable dans les tests

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stopping.clear()
        self.wake.clear()
        self.thread = threading.Thread(target=self._loop, name='follow', daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=5)
            self.thread = None

    def _loop(self) -> None:
        if self.stopping.wait(self.startup_delay):
            return
        while not self.stopping.is_set():
            try:
                self.run_once()
            except Exception:
                log.exception('Échec inattendu du suivi automatique')
            self.wake.wait(self.tick)
            self.wake.clear()

    def run_once(self, now: float | None = None) -> str | None:
        """Vérifie au plus une série due ; renvoie son adresse (None si rien n'était à faire)."""
        now = self.clock() if now is None else now
        cfg = load_config()
        quiet = in_quiet(datetime.fromtimestamp(now).hour, cfg.quiet) and not self.forced
        if not cfg.enabled or now < self.next_at or quiet:
            return None
        with connect() as c:
            rows = db.list_followed(c)
        row = pick_due(rows, now, cfg.interval, self.retry_at)
        if row is None:
            self.forced = False  # tout a été vérifié
            return None
        self._check(row['url'], row['title'], now, cfg.interval)
        return row['url']

    def _check(self, url: str, title: str, now: float, interval: float) -> None:
        try:
            view = refresh_service.start_refresh(url, title)
        except (ConflictError, CooldownError) as e:
            log.info('Suivi de %s reporté : %s', url, e)
            self.retry_at[url] = now + self.tick
            return
        result = self._wait(view['id'])
        if result is None:  # arrêt du serveur
            return
        status = result['status']
        if status == RefreshStatus.DONE:
            self.failures.pop(url, None)
            self.retry_at.pop(url, None)
            self.abandoned.pop(url, None)
            if self.alerts.pop(url, None) is not None:
                bus.publish(
                    EventType.FOLLOW_NOTE, {'url': url, 'title': title, 'message': 'La vérification fonctionne de nouveau.'}
                )
            with connect() as c:
                db.mark_checked(c, url, self.clock())
        elif status == RefreshStatus.ERROR:
            n = self.failures[url] = self.failures.get(url, 0) + 1
            if n >= MAX_FAILURES:
                log.warning('Suivi de %s abandonné après %s échecs ; nouvelle tentative au prochain cycle.', url, n)
                self.failures.pop(url, None)
                self.retry_at.pop(url, None)
                with connect() as c:
                    db.mark_checked(c, url, self.clock())
                self._alert(url, title, result.get('error'))
            else:
                self.retry_at[url] = self.clock() + min(BACKOFF * 2 ** (n - 1), interval)
        else:  # annulée par l'utilisateur
            self.retry_at[url] = self.clock() + BACKOFF
        self.next_at = self.clock() + self.spacing

    def _alert(self, url: str, title: str, error: str | None) -> None:
        """Compte un cycle abandonné ; à partir de ALERT_AFTER_CYCLES de suite, signale la série en échec."""
        cycles = self.abandoned[url] = self.abandoned.get(url, 0) + 1
        if cycles < ALERT_AFTER_CYCLES:
            return
        message = f'Vérification impossible depuis {cycles} cycles ({cycles * MAX_FAILURES} tentatives)' + (
            f' : {error}' if error else '.'
        )
        self.alerts[url] = message
        bus.publish(EventType.FOLLOW_NOTE, {'url': url, 'title': title, 'message': message})

    def _wait(self, rid: int) -> dict[str, Any] | None:
        while not self.stopping.is_set():
            view = refresh_service.refresh_state(rid)
            if view['status'] != RefreshStatus.RUNNING:
                return {**view, 'status': RefreshStatus(view['status'])}
            self.stopping.wait(self.poll)
        return None

    def trigger(self) -> int:
        """Demande la vérification de toutes les séries suivies maintenant ; renvoie leur nombre."""
        with connect() as c:
            db.reset_checks(c)
            count = len(db.list_followed(c))
        self.retry_at.clear()
        self.failures.clear()
        self.next_at = 0.0
        self.forced = count > 0
        self.wake.set()
        return count


scheduler = Scheduler()


def _note(url: str, title: str, message: str) -> None:
    NOTES[url] = message
    bus.publish(EventType.FOLLOW_NOTE, {'url': url, 'title': title, 'message': message})


def auto_download(url: str, added: list[str]) -> None:
    """Télécharge les chapitres ajoutés d'une série suivie avec téléchargement automatique, avec ses derniers réglages.
    Une série d'un groupe passe par le groupe : un chapitre déjà pris (ou en cours) sur l'autre source est ignoré."""
    if not added:
        return
    with connect() as c:
        row = db.get_series(c, url)
        if not row or not row['follow'] or not row['auto_download']:
            return
        prefs = db.get_prefs(c, url)
    title = row['title']
    cap = load_config().max_chapters
    if len(added) > cap:
        _note(
            url,
            title,
            f'{len(added)} nouveaux chapitres : trop pour un téléchargement automatique (limite {cap}). Choisissez-les vous-même.',
        )
        return
    options: dict[str, Any] = {'chapters': added}
    if prefs:
        options.update(format=prefs['format'], lecture=prefs['lecture'], grouping=prefs['grouping'], size=prefs['size'])
    if row['group_id']:
        options['group'] = row['group_id']
    else:
        options['url'] = url
    try:
        jobs_service.create_job(JobIn(**options))
    except (ConflictError, InvalidInputError) as e:
        _note(url, title, f'Téléchargement automatique ignoré : {e}')
        return
    _note(
        url,
        title,
        f'{len(added)} nouveau{"x" if len(added) > 1 else ""} chapitre{"s" if len(added) > 1 else ""} envoyé{"s" if len(added) > 1 else ""} au téléchargement.',
    )


refresh_service.after_save.append(auto_download)


def _quiet_text(quiet: tuple[int, int] | None) -> str:
    return f'{quiet[0]}-{quiet[1]}' if quiet else ''


def get_settings() -> dict[str, Any]:
    cfg = load_config()
    return {
        'enabled': cfg.enabled,
        'interval_hours': cfg.interval / 3600,
        'quiet': _quiet_text(cfg.quiet),
        'max_chapters': cfg.max_chapters,
    }


def update_settings(b: FollowSettingsIn) -> dict[str, Any]:
    if b.quiet is not None and b.quiet != '' and parse_quiet(b.quiet) is None:
        raise InvalidInputError('Heures calmes invalides : utilisez « 23-7 » (heures de 0 à 23, début différent de la fin).')
    with connect() as c:
        if b.enabled is not None:
            db.save_setting(c, 'follow_enabled', '1' if b.enabled else '0')
        if b.interval_hours is not None:
            db.save_setting(c, 'follow_interval', f'{b.interval_hours:g}')
        if b.quiet is not None:
            db.save_setting(c, 'follow_quiet', b.quiet)
        if b.max_chapters is not None:
            db.save_setting(c, 'follow_max_chapters', str(b.max_chapters))
    if b.enabled:
        scheduler.wake.set()
    return get_settings()


def set_follow(b: FollowIn) -> dict[str, Any]:
    """Suit ou ne suit plus une série déjà enregistrée ; le téléchargement automatique exige le suivi."""
    url = canon(b.url)
    with connect() as c:
        if not db.get_series(c, url):
            raise NotFoundError('Série non enregistrée.')
        db.set_follow(c, url, b.follow, b.auto_download)
        row = db.get_series(c, url)
    if not b.follow:
        for table in (scheduler.failures, scheduler.retry_at, scheduler.abandoned, scheduler.alerts):
            table.pop(url, None)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': url})
    return {'url': url, 'follow': bool(row['follow']), 'auto_download': bool(row['auto_download'])}


def status() -> dict[str, Any]:
    cfg = load_config()
    with connect() as c:
        rows = db.list_followed(c)
    series = [
        {
            'url': r['url'],
            'title': r['title'],
            'auto_download': bool(r['auto_download']),
            'last_check': r['last_check'],
            'last_new': r['last_new'],
            'next_check': None if r['last_check'] is None else r['last_check'] + cfg.interval,
            'failures': scheduler.failures.get(r['url'], 0),
            'note': NOTES.get(r['url'], ''),
            'alert': scheduler.alerts.get(r['url'], ''),
        }
        for r in rows
    ]
    pending = [x['next_check'] for x in series]
    due = None if None in pending else min(pending, default=None)
    return {
        'settings': get_settings(),
        'running': bool(scheduler.thread and scheduler.thread.is_alive()) and cfg.enabled,
        'next_check': due,
        'series': series,
    }


def run_now() -> dict[str, Any]:
    """Lance une vérification immédiate de toutes les séries suivies (une à la fois, en arrière-plan)."""
    if not load_config().enabled:
        raise ConflictError('Le suivi automatique est désactivé.')
    scheduler.trigger()
    return status()
