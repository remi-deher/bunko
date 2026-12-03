"""Actualisation asynchrone de la liste des chapitres : états intermédiaires, annulation, réessai limité."""

import logging
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, MutableMapping
from typing import Any

from bunko import db as database
from bunko import sources
from bunko.browser import pool
from bunko.browser.client import WorkerYielded
from bunko.browser.commands import WorkerCommand
from bunko.contracts import EventType, RefreshPhase, RefreshStatus
from bunko.errors import ConflictError, CooldownError, NotFoundError
from bunko.events import bus
from bunko.processes import run_json_worker, stop_proc
from bunko.services import libraries
from bunko.services import library as library_service
from bunko.services import lookup as lookup_service
from bunko.services.library import canon, is_registered, save_series

log = logging.getLogger(__name__)

REFRESH: dict[int, dict[str, Any]] = {}


class _PersistentFails(MutableMapping[str, tuple[int, float]]):
    """Échecs d'actualisation par série → (nombre, instant du dernier) ; stockés en base pour que le délai d'attente survive
    à un redémarrage (sans cela, redémarrer le serveur contournerait la limite de reprises imposée par la source)."""

    def __getitem__(self, url: str) -> tuple[int, float]:
        with database.connect() as c:
            row = database.get_refresh_failure(c, url)
        if row is None:
            raise KeyError(url)
        return row['count'], row['last']

    def __setitem__(self, url: str, value: tuple[int, float]) -> None:
        with database.connect() as c:
            database.set_refresh_failure(c, url, value[0], value[1])

    def __delitem__(self, url: str) -> None:
        with database.connect() as c:
            database.delete_refresh_failure(c, url)

    def __iter__(self) -> Iterator[str]:
        with database.connect() as c:
            return iter([r['url'] for r in database.list_refresh_failures(c)])

    def __len__(self) -> int:
        with database.connect() as c:
            return len(database.list_refresh_failures(c))

    def pop(self, url, *default):  # un seul aller-retour, sans lecture préalable
        with database.connect() as c:
            row = database.get_refresh_failure(c, url)
            database.delete_refresh_failure(c, url)
        if row is not None:
            return row['count'], row['last']
        if default:
            return default[0]
        raise KeyError(url)

    def clear(self) -> None:
        with database.connect() as c:
            database.clear_refresh_failures(c)


FAILS: MutableMapping[str, tuple[int, float]] = _PersistentFails()
rlock = threading.Lock()
# Rappels appelés après chaque enregistrement réussi avec (url, chapitres ajoutés) : le suivi y branche le téléchargement automatique.
after_save: list[Callable[[str, list[str]], None]] = []
TOTAL_TIMEOUT = 240


def cooldown(url: str) -> int:
    """Secondes à patienter avant un nouvel essai après des échecs (sources qui l'imposent)."""
    n, last = FAILS.get(url, (0, 0.0))
    source = sources.for_url(url)
    if not (source and source.failure_cooldown) or not n:
        return 0
    return max(0, int((30 if n < 3 else 300) - (time.time() - last)))


def _seconds(n: int) -> str:
    return f'{n} seconde{"s" if n > 1 else ""} écoulée{"s" if n > 1 else ""}'


def refresh_view(st: dict[str, Any]) -> dict[str, Any]:
    now = time.time()
    elapsed = int((st['ended'] or now) - st['started'])
    phase = st['progress'].get('phase')
    msg = {
        RefreshPhase.CHALLENGE: f'Vérification de sécurité en cours — {_seconds(elapsed)}',
        RefreshPhase.PAGES: f'Chargement des chapitres… ({st["progress"].get("found", 0)} trouvés)',
    }.get(phase)
    if not msg:
        msg = 'Ouverture de la série…' if phase in (None, RefreshPhase.OPEN) else 'Chargement des chapitres…'
    if st['status'] == RefreshStatus.RUNNING and phase == RefreshPhase.LOADING:
        msg = f'Chargement des chapitres… {_seconds(elapsed)}'
    return {
        'id': st['id'],
        'url': st['url'],
        'status': st['status'],
        'phase': phase,
        'message': msg if st['status'] == RefreshStatus.RUNNING else '',
        'elapsed': elapsed,
        'error': st['error'],
        'retry_after': cooldown(st['url']) if st['status'] == RefreshStatus.ERROR else 0,
        'failures': FAILS.get(st['url'], (0, 0.0))[0],
    }


def _persistent_browser(url: str) -> Any:
    """Navigateur déjà chaud de la source, ou None (script de test, source HTTP)."""
    if lookup_service.has_custom_lookup():
        return None
    return pool.worker_for_url(url)


def run_refresh(st: dict[str, Any]) -> None:
    url = st['url']
    err_lines: list[str] = []

    def on_spawn(proc: subprocess.Popen[str]) -> None:
        with rlock:
            st['proc'] = proc
            cancelled = st['cancelled']
        if cancelled:
            stop_proc(proc)

    def on_progress(prog: dict[str, Any]) -> None:
        with rlock:
            st['progress'] = prog
            if st['cancelled']:
                return
            view = refresh_view(st)
        bus.publish(EventType.REFRESH_UPDATED, view)

    final_view: dict[str, Any] | None = None
    try:
        worker = _persistent_browser(url)
        if worker is not None:
            # Même Chrome que la recherche : le cookie Cloudflare est déjà là, pas de second navigateur.
            with rlock:
                st['worker'] = worker
            while True:
                try:
                    rows = worker.call(
                        WorkerCommand.CHAPTERS,
                        url,
                        timeout=TOTAL_TIMEOUT,
                        on_progress=on_progress,
                        should_cancel=lambda: st['cancelled'],
                    )
                    break
                except WorkerYielded:
                    with rlock:
                        if st['cancelled']:
                            return
                    on_progress({'phase': 'loading'})
            with rlock:
                if st['cancelled']:
                    return
            if not rows:
                raise RuntimeError('La source ne répond pas ou le navigateur hors écran a échoué.')
            result = rows[0]
        else:
            run = run_json_worker(
                [*lookup_service.worker_cmd(), 'chapters', url],
                timeout=TOTAL_TIMEOUT,
                on_spawn=on_spawn,
                on_progress=on_progress,
            )
            err_lines = run.stderr
            with rlock:
                if st['cancelled']:
                    return
            if run.timed_out:
                raise RuntimeError(f'La source n’a pas répondu en {TOTAL_TIMEOUT} secondes.')
            if run.result is None:
                raise RuntimeError('La source ne répond pas ou le navigateur hors écran a échoué.')
            if run.result.get('error'):
                raise RuntimeError(run.result['error'])
            result = run.result
        _, slug = sources.series_url_and_slug(url)
        is_new = not is_registered(url)
        added = save_series(url, slug, st['title'], result)
        if is_new and st.get('library_id') is not None:
            libraries.assign_series(url, st['library_id'])
        for hook in after_save:
            try:
                hook(url, added)
            except Exception:
                log.exception('Rappel après enregistrement échoué pour %s', url)
        with rlock:
            FAILS.pop(url, None)
            st['status'] = RefreshStatus.DONE
    except Exception as e:
        if err_lines:
            log.warning('Actualisation échouée pour %s (%s) — stderr :\n%s', url, e, '\n'.join(err_lines))
        else:
            log.warning('Actualisation échouée pour %s : %s', url, e)
        with rlock:
            if not st['cancelled']:
                st['status'] = RefreshStatus.ERROR
                st['error'] = str(e)
                n, _ = FAILS.get(url, (0, 0.0))
                FAILS[url] = (n + 1, time.time())
    finally:
        with rlock:
            st['ended'] = time.time()
            st['alive'] = False
            if not st['cancelled']:
                final_view = refresh_view(st)
        if final_view is not None:
            bus.publish(EventType.REFRESH_UPDATED, final_view)


def start_refresh(raw_url: str, title: str | None, library_id: int | None = None) -> dict[str, Any]:
    """Lance une actualisation (ou renvoie celle déjà en cours pour cette série).
    `library_id` ne s'applique qu'à une série nouvelle."""
    url = canon(raw_url)
    if library_id is not None:
        libraries.require_library(library_id)
    with rlock:
        for old in [k for k, v in REFRESH.items() if not v['alive'] and time.time() - (v['ended'] or 0) > 3600]:
            REFRESH.pop(old)
        running = next((v for v in REFRESH.values() if v['alive']), None)
        if running:
            if running['url'] == url and not running['cancelled']:
                return refresh_view(running)
            raise ConflictError('Une actualisation est déjà en cours ; annulez-la ou attendez sa fin.')
        wait = cooldown(url)
        if wait:
            raise CooldownError(f'Plusieurs essais ont échoué : patientez {wait} secondes avant de réessayer.', retry_after=wait)
        rid = max(REFRESH, default=0) + 1
        st = REFRESH[rid] = {
            'id': rid,
            'url': url,
            'title': title,
            'library_id': library_id,
            'status': RefreshStatus.RUNNING,
            'progress': {},
            'error': None,
            'started': time.time(),
            'ended': None,
            'cancelled': False,
            'alive': True,
            'proc': None,
        }
        view = refresh_view(st)
        bus.publish(EventType.REFRESH_UPDATED, view)
        threading.Thread(target=run_refresh, args=(st,), daemon=True).start()
    return view


def _get(rid: int) -> dict[str, Any]:
    st = REFRESH.get(rid)
    if not st:
        raise NotFoundError('Actualisation introuvable.')
    return st


def refresh_state(rid: int) -> dict[str, Any]:
    with rlock:
        return refresh_view(_get(rid))


def cancel_refresh(rid: int) -> dict[str, Any]:
    with rlock:
        st = _get(rid)
        stoppers = _mark_cancelled(st)
        view = refresh_view(st)
    _stop(stoppers)
    if stoppers is not None:
        bus.publish(EventType.REFRESH_UPDATED, view)
    return view


def _mark_cancelled(st: dict[str, Any]) -> tuple[Any, Any, str] | None:
    """Marque une actualisation en cours comme annulée (sous `rlock`) ; renvoie (processus, worker) à arrêter, ou None si
    elle était déjà terminée."""
    if st['status'] != RefreshStatus.RUNNING:
        return None
    st['cancelled'] = True
    st['status'] = RefreshStatus.CANCELLED
    st['ended'] = time.time()
    return st['proc'], st.get('worker'), st['url']


def _stop(stoppers: tuple[Any, Any, str] | None) -> None:
    """Arrête, hors du verrou, ce que `_mark_cancelled` a renvoyé."""
    if stoppers is None:
        return
    proc, worker, url = stoppers
    if worker is not None:
        worker.cancel(url)
    if proc:
        stop_proc(proc)


def is_refreshing(url: str) -> bool:
    """Vrai si une actualisation est actuellement en cours pour `url`."""
    with rlock:
        return any(v['alive'] and not v['cancelled'] and v['url'] == url for v in REFRESH.values())


def stop_all() -> None:
    """Arrête toute actualisation en cours lors de l'extinction du serveur."""
    with rlock:
        stoppers = [_mark_cancelled(st) for st in REFRESH.values()]
    for s in stoppers:
        _stop(s)


def _refuse_if_refreshing(url: str) -> None:
    if is_refreshing(url):
        raise ConflictError('Une actualisation est en cours pour cette série ; annulez-la d’abord.')


def _forget(url: str, _delete_files: bool) -> None:
    with rlock:
        FAILS.pop(url, None)


library_service.removal_checks.append(_refuse_if_refreshing)
library_service.series_removing.append(_forget)
