"""Actualisation asynchrone de la liste des chapitres : états intermédiaires, annulation, réessai limité."""

import json
import subprocess
import threading
import time

from rayon import sources
from rayon.config import ROOT
from rayon.errors import AppError
from rayon.processes import child_env, stop_proc
from rayon.services import lookup as lookup_service
from rayon.services.library import canon, save_series

REFRESH = {}
FAILS = {}
rlock = threading.Lock()
TOTAL_TIMEOUT = 240


def cooldown(url):
    """Secondes à patienter avant un nouvel essai après des échecs (sources qui l'imposent)."""
    n, last = FAILS.get(url, (0, 0))
    source = sources.for_url(url)
    if not (source and source.failure_cooldown) or not n:
        return 0
    return max(0, int((30 if n < 3 else 300) - (time.time() - last)))


def _seconds(n):
    return f'{n} seconde{"s" if n > 1 else ""} écoulée{"s" if n > 1 else ""}'


def refresh_view(st):
    now = time.time()
    elapsed = int((st['ended'] or now) - st['started'])
    phase = st['progress'].get('phase')
    msg = {
        'challenge': f'Vérification de sécurité en cours — {_seconds(elapsed)}',
        'pages': f'Chargement des chapitres… ({st["progress"].get("found", 0)} trouvés)',
    }.get(phase)
    if not msg:
        msg = 'Ouverture de la série…' if phase in (None, 'open') else 'Chargement des chapitres…'
    if st['status'] == 'running' and phase == 'loading':
        msg = f'Chargement des chapitres… {_seconds(elapsed)}'
    return {
        'id': st['id'],
        'url': st['url'],
        'status': st['status'],
        'phase': phase,
        'message': msg if st['status'] == 'running' else '',
        'elapsed': elapsed,
        'error': st['error'],
        'retry_after': cooldown(st['url']) if st['status'] == 'error' else 0,
        'failures': FAILS.get(st['url'], (0, 0))[0],
    }


def run_refresh(st):
    url = st['url']
    try:
        proc = subprocess.Popen(
            [*lookup_service.worker_cmd(), 'chapters', url],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            cwd=ROOT,
            env=child_env(),
            start_new_session=True,
        )
        st['proc'] = proc
        if st['cancelled']:
            stop_proc(proc)
        watchdog = threading.Timer(TOTAL_TIMEOUT, lambda: (st.update(timeout=True), stop_proc(proc)))
        watchdog.start()
        result = None
        try:
            for line in proc.stdout:
                if line.startswith('PROGRESS:'):
                    try:
                        st['progress'] = json.loads(line[9:])
                    except ValueError:
                        pass
                elif line.startswith('RESULT:'):
                    try:
                        result = json.loads(line[7:])
                    except ValueError:
                        pass
            proc.wait()
        finally:
            watchdog.cancel()
        if st['cancelled']:
            return
        if st.get('timeout'):
            raise RuntimeError(f'La source n’a pas répondu en {TOTAL_TIMEOUT} secondes.')
        if result is None:
            raise RuntimeError('La source ne répond pas ou le navigateur hors écran a échoué.')
        if result.get('error'):
            raise RuntimeError(result['error'])
        _, slug = sources.series_url_and_slug(url)
        save_series(url, slug, st['title'], result)
        FAILS.pop(url, None)
        st['status'] = 'done'
    except Exception as e:
        if not st['cancelled']:
            st['status'] = 'error'
            st['error'] = str(e)
            n, _ = FAILS.get(url, (0, 0))
            FAILS[url] = (n + 1, time.time())
    finally:
        st['ended'] = time.time()
        st['alive'] = False


def start_refresh(raw_url, title):
    """Lance une actualisation (ou renvoie celle déjà en cours pour cette série)."""
    url = canon(raw_url)
    with rlock:
        for old in [k for k, v in REFRESH.items() if not v['alive'] and time.time() - (v['ended'] or 0) > 3600]:
            REFRESH.pop(old)
        running = next((v for v in REFRESH.values() if v['alive']), None)
        if running:
            if running['url'] == url and not running['cancelled']:
                return refresh_view(running)
            raise AppError(409, 'Une actualisation est déjà en cours ; annulez-la ou attendez sa fin.')
        wait = cooldown(url)
        if wait:
            raise AppError(429, f'Plusieurs essais ont échoué : patientez {wait} secondes avant de réessayer.')
        rid = max(REFRESH, default=0) + 1
        st = REFRESH[rid] = {
            'id': rid,
            'url': url,
            'title': title,
            'status': 'running',
            'progress': {},
            'error': None,
            'started': time.time(),
            'ended': None,
            'cancelled': False,
            'alive': True,
            'proc': None,
        }
        threading.Thread(target=run_refresh, args=(st,), daemon=True).start()
    return refresh_view(st)


def _get(rid):
    st = REFRESH.get(rid)
    if not st:
        raise AppError(404, 'Actualisation introuvable.')
    return st


def refresh_state(rid):
    return refresh_view(_get(rid))


def cancel_refresh(rid):
    st = _get(rid)
    if st['status'] == 'running':
        st['cancelled'] = True
        st['status'] = 'cancelled'
        st['ended'] = time.time()
        if st['proc']:
            stop_proc(st['proc'])
    return refresh_view(st)
