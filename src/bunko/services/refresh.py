"""Actualisation asynchrone de la liste des chapitres : états intermédiaires, annulation, réessai limité."""

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any

from bunko import sources
from bunko.contracts import EventType, RefreshPhase, RefreshStatus
from bunko.errors import ConflictError, CooldownError, NotFoundError
from bunko.events import bus
from bunko.processes import run_json_worker, stop_proc
from bunko.services import libraries
from bunko.services import lookup as lookup_service
from bunko.services.library import canon, is_registered, save_series

log = logging.getLogger(__name__)

REFRESH: dict[int, dict[str, Any]] = {}
FAILS: dict[str, tuple[int, float]] = {}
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
    source = sources.for_url(url)
    if source is None or not source.needs_browser:
        return None
    from bunko.services.search import WORKERS

    return WORKERS.get(source.id)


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
            rows = worker.call('chapters', url, timeout=TOTAL_TIMEOUT, on_progress=on_progress)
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
            raise CooldownError(f'Plusieurs essais ont échoué : patientez {wait} secondes avant de réessayer.')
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
    cancelled_now = False
    with rlock:
        st = _get(rid)
        proc = None
        worker = None
        if st['status'] == RefreshStatus.RUNNING:
            st['cancelled'] = True
            st['status'] = RefreshStatus.CANCELLED
            st['ended'] = time.time()
            proc = st['proc']
            worker = st.get('worker')
            cancelled_now = True
        view = refresh_view(st)
    if worker is not None:
        worker.cancel()
    if proc:
        stop_proc(proc)
    if cancelled_now:
        bus.publish(EventType.REFRESH_UPDATED, view)
    return view


def is_refreshing(url: str) -> bool:
    """Vrai si une actualisation est actuellement en cours pour `url`."""
    with rlock:
        return any(v['alive'] and not v['cancelled'] and v['url'] == url for v in REFRESH.values())


def stop_all() -> None:
    """Arrête toute actualisation en cours lors de l'extinction du serveur."""
    with rlock:
        procs = []
        workers = []
        for st in REFRESH.values():
            if st['status'] == RefreshStatus.RUNNING:
                st['cancelled'] = True
                st['status'] = RefreshStatus.CANCELLED
                st['ended'] = time.time()
                if st['proc']:
                    procs.append(st['proc'])
                if st.get('worker') is not None:
                    workers.append(st['worker'])
    for worker in workers:
        worker.cancel()
    for proc in procs:
        stop_proc(proc)
