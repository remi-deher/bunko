"""Tâches de téléchargement : file d'attente, exécution en série dans un sous-processus, annulation."""

import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from bunko import db
from bunko.browser import pool
from bunko.config import env, env_float
from bunko.contracts import NUM_RE, RETRYABLE_JOB_STATUSES, ChapterState, EventType, Grouping, GroupPlanIn, JobIn, JobStatus
from bunko.contracts.limits import BATCH_SIZE
from bunko.db import connect
from bunko.download.options import DownloadOptions
from bunko.download.progress import apply_event
from bunko.errors import ConflictError, InvalidInputError, NotFoundError
from bunko.events import bus
from bunko.naming import canon_chapter, num
from bunko.processes import parse_ipc_line, spawn_process, stop_proc
from bunko.services.groups import group_detail
from bunko.services.libraries import series_paths
from bunko.services.library import canon, source_name

log = logging.getLogger(__name__)

QUEUE: queue.Queue[int] = queue.Queue()
PROCESSES: dict[int, subprocess.Popen[str]] = {}
LOCK = threading.Lock()


def script_cmd() -> list[str]:
    """Commande du téléchargeur : MANGA_SCRIPT (tests) ou le module bunko.download."""
    script = env('MANGA_SCRIPT')
    return [str(Path(script))] if script else ['-m', 'bunko.download']


def _emit_job(job: int) -> None:
    with connect() as c:
        row = db.get_job(c, job)
        if not row:
            return
        series = db.get_series(c, row['url'])
    view = job_view(row)
    view['title'] = _title(series['title'] if series else None, view['url'])
    bus.publish(EventType.JOB_UPDATED, view)


HISTORY_PAGE = 20


def _title(series_title: str | None, url: str) -> str:
    """Titre affiché pour une tâche : celui de sa série, à défaut son adresse."""
    return series_title or url


def _enqueue(*jobs: int) -> None:
    """Annonce les nouvelles tâches à l'interface puis les met dans la file d'exécution."""
    for job in jobs:
        _emit_job(job)
        QUEUE.put(job)


def _release_browser_profile(url: str) -> None:
    """Laisse le profil Chrome (et son cookie Cloudflare) au téléchargement si le navigateur de recherche est inactif."""
    pool.release_profile(url)


def _folder_args(url: str) -> list[str]:
    """Dossiers des images et des livres de la série, selon sa bibliothèque (le téléchargeur ne lit pas la base)."""
    paths = series_paths(url)
    naming = ['--nom-livres', paths.prefix] if paths.prefix else []
    return ['--dossier', str(paths.images), '--destination', str(paths.books), *naming]


def job_options(row) -> DownloadOptions:
    """Options du téléchargeur pour une tâche enregistrée (la taille de lot ne vaut que pour le regroupement « lots »)."""
    return DownloadOptions(
        format=row['format'],
        lecture=row['lecture'],
        grouping=row['grouping'],
        batch_size=row['size'] if row['grouping'] == Grouping.BATCHES else None,
        replace=bool(row['replace']),
    )


def _run(job: int) -> None:
    with connect() as c:
        row = db.get_job(c, job)
        if not row or row['status'] != JobStatus.PENDING:
            return
        db.start_job(c, job)
    _emit_job(job)
    _release_browser_profile(row['url'])
    args = [
        sys.executable,
        '-u',
        *script_cmd(),
        row['url'],
        '--selection',
        row['selection'],
        *job_options(row).to_argv(),
        '--progress-json',
        *_folder_args(row['url']),
    ]
    p = spawn_process(args, merge_stderr=True)
    with LOCK:
        PROCESSES[job] = p
        with connect() as c:
            current = db.job_status(c, job)
        if current == JobStatus.CANCELLED:
            stop_proc(p)
    idle_timeout = env_float('BUNKO_JOB_IDLE_TIMEOUT')
    last_activity = time.monotonic()
    timed_out = False
    done_event = threading.Event()

    def _watchdog() -> None:
        nonlocal timed_out
        step = min(1.0, max(0.05, idle_timeout / 4))
        while not done_event.wait(step):
            if time.monotonic() - last_activity >= idle_timeout:
                timed_out = True
                stop_proc(p)
                return

    threading.Thread(target=_watchdog, daemon=True).start()
    lines: list[str] = []
    progress: dict[str, Any] = {}
    last_sse = 0.0
    last_db_flush = 0.0
    dirty = False
    try:
        assert p.stdout is not None
        for raw in p.stdout:
            last_activity = time.monotonic()
            line = raw.rstrip()
            is_chapter = False
            kind, ev = parse_ipc_line(line)
            if kind == 'PROGRESS':  # événement structuré : alimente la progression, pas le journal
                if isinstance(ev, dict):
                    apply_event(progress, ev)
                    is_chapter = ev.get('event') == 'chapter'
            else:
                lines = (lines + [line])[-40:]
            dirty = True
            now = time.monotonic()
            if is_chapter or now - last_sse >= 0.2:
                bus.publish(EventType.JOB_PROGRESS, {'id': job, 'progress': dict(progress), 'detail': '\n'.join(lines)})
                last_sse = now
            if is_chapter or now - last_db_flush >= 2.0:
                with connect() as c:
                    db.set_job_log(c, job, '\n'.join(lines), progress)
                last_db_flush = now
                dirty = False
    finally:
        done_event.set()
        if p.stdout:
            p.stdout.close()
    code = p.wait()
    if timed_out:
        lines = (lines + [f'Délai d’inactivité dépassé ({int(idle_timeout)} s sans activité).'])[-40:]
        dirty = True
    completed_ok = False
    with connect() as c:
        if dirty:
            db.set_job_log(c, job, '\n'.join(lines), progress)
        if db.job_status(c, job) != JobStatus.CANCELLED:
            final_status = JobStatus.DONE if code == 0 and not timed_out else JobStatus.ERROR
            db.set_job_status(c, job, final_status)
            completed_ok = final_status == JobStatus.DONE
    _emit_job(job)
    if completed_ok:
        bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': row['url']})


def work() -> None:
    """Boucle du thread d'exécution : une tâche à la fois."""
    while True:
        job = QUEUE.get()
        try:
            _run(job)
        except Exception as e:
            log.exception('Échec inattendu de la tâche %s', job)
            with connect() as c:
                db.fail_job(c, job, str(e))
            _emit_job(job)
        finally:
            with LOCK:
                PROCESSES.pop(job, None)
            QUEUE.task_done()


def start_worker() -> None:
    threading.Thread(target=work, daemon=True).start()


def stop_all() -> None:
    """Arrête les sous-processus de téléchargement en cours lors de l'extinction du serveur."""
    with LOCK:
        procs = list(PROCESSES.values())
    for p in procs:
        stop_proc(p)


def create_job(b: JobIn) -> dict[str, Any]:
    """Crée une tâche pour une série, ou (si `b.group`) une tâche par source d'un groupe."""
    if b.grouping == Grouping.BATCHES and (b.size is None or not BATCH_SIZE.min <= b.size <= BATCH_SIZE.max):
        raise InvalidInputError('Options invalides.')
    _check_numbers(b.chapters + b.redo)
    if b.group is not None:
        if b.replace:
            raise InvalidInputError('Recréer un livre se demande depuis la fiche d’une source, pas depuis un groupe.')
        return add_group_jobs(b)
    if not b.url:
        raise InvalidInputError('Indiquez une série ou un groupe.')
    url = canon(b.url)
    with connect() as c:
        row = db.get_series(c, url)
        if not row or not set(b.chapters).issubset(set(row['chapters'])):
            raise InvalidInputError('Actualisez la liste des chapitres avant de télécharger.')
        chapters = sorted(dict.fromkeys(b.chapters), key=num)
        job = db.insert_job(
            c,
            url,
            ','.join(chapters),
            b.format,
            b.lecture,
            b.grouping,
            b.size if b.grouping == Grouping.BATCHES else None,
            replace=b.replace,
        )
    _enqueue(job)
    return {'id': job}


def _check_numbers(chapters: list[str]) -> None:
    if any(not re.fullmatch(NUM_RE, x) for x in chapters):
        raise InvalidInputError('Numéro de chapitre invalide.')


def plan_group_download(
    gid: int, chapters: list[str], prefer: str | None, redo: list[str]
) -> tuple[dict[str, list[str]], list[dict[str, str]], list[str]]:
    """Répartit les chapitres entre les sources d'un groupe : source préférée d'abord, repli sur l'autre.
    Un chapitre déjà téléchargé (quelle que soit la source) est ignoré, sauf s'il est demandé en `redo` : il est alors
    pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré.
    Un chapitre dont la dernière tâche a échoué sur une source est repris sur la source suivante de l'ordre de priorité ;
    si toutes ont échoué, on repart de la première."""
    d = group_detail(gid)
    lists = {m['url']: set(m['chapter_list']) for m in d['members']}
    src = {m['url']: m['source'] for m in d['members']}
    if prefer is not None and prefer not in lists:
        raise InvalidInputError('Cette source ne fait pas partie du groupe.')
    first = prefer or d['preferred']
    order = [first] + [u for u in d['order'] if u != first]
    union = set(d['chapters'])
    redo_set = {canon_chapter(r) for r in redo}
    plan: dict[str, list[str]] = {}
    skipped: list[dict[str, str]] = []
    for ch in sorted({canon_chapter(x) for x in chapters}, key=num):
        if ch not in union:
            raise InvalidInputError('Actualisez la liste des chapitres avant de télécharger.')
        st = d['states'][ch]
        cands = [u for u in order if ch in lists[u]]
        if st['state'] in (ChapterState.RUNNING, ChapterState.PENDING):
            skipped.append({'chapter': ch, 'reason': 'déjà dans une tâche active'})
            continue
        if st['state'] == ChapterState.DOWNLOADED:
            if ch not in redo_set:
                skipped.append({'chapter': ch, 'reason': f'déjà téléchargé ({st["source"]})'})
                continue
            cands = [u for u in cands if st['per_source'].get(src[u]) != ChapterState.DOWNLOADED]
            if not cands:
                skipped.append({'chapter': ch, 'reason': 'déjà téléchargé, aucune autre source'})
                continue
        failed = {name for name, state in st['per_source'].items() if state == ChapterState.ERROR}
        pick = next((u for u in cands if src[u] not in failed), cands[0])
        plan.setdefault(pick, []).append(ch)
    return plan, skipped, order


def group_plan(gid: int, chapters: list[str], prefer: str | None, redo: list[str]) -> dict[str, Any]:
    """Répartition d'un téléchargement de groupe : `plan` (fiche → chapitres triés, dans l'ordre de priorité), `order` et
    `skipped`. La même fonction sert à l'aperçu (`preview_group_plan`) et à la création des tâches (`add_group_jobs`)."""
    plan, skipped, order = plan_group_download(gid, chapters, canon(prefer) if prefer else None, redo)
    return {'plan': {u: sorted(plan[u], key=num) for u in order if u in plan}, 'order': order, 'skipped': skipped}


def preview_group_plan(b: GroupPlanIn) -> dict[str, Any]:
    """Répartition qu'aurait `create_job` pour ce groupe, sans créer de tâche."""
    _check_numbers(b.chapters + b.redo)
    return group_plan(b.group, b.chapters, b.prefer, b.redo)


def add_group_jobs(b: JobIn) -> dict[str, Any]:
    assert b.group is not None
    result = group_plan(b.group, b.chapters, b.prefer, b.redo)
    plan = result['plan']
    if not plan:
        raise ConflictError('Rien à télécharger : les chapitres sélectionnés sont déjà téléchargés ou dans une tâche active.')
    batch = os.urandom(4).hex()
    ids: list[int] = []
    with connect() as c:
        for u, chapters in plan.items():  # un job par source, dans l'ordre de priorité ; un même lot partage `batch`
            ids.append(
                db.insert_job(
                    c,
                    u,
                    ','.join(chapters),
                    b.format,
                    b.lecture,
                    b.grouping,
                    b.size if b.grouping == Grouping.BATCHES else None,
                    batch,
                )
            )
    _enqueue(*ids)
    return {'id': ids[0], 'ids': ids, 'batch': batch, 'plan': plan, 'skipped': result['skipped']}


def job_view(row) -> dict[str, Any]:
    d = dict(row)
    d['source'] = source_name(d['url'])
    d['chapter_count'] = len(d['selection'].split(','))
    return d


def list_jobs() -> list[dict[str, Any]]:
    with connect() as c:
        titles = db.series_titles(c)
        out = [job_view(x) for x in db.list_jobs(c)]
    for d in out:
        d['title'] = _title(titles.get(d['url']), d['url'])
    return out


def history(offset: int = 0, limit: int = HISTORY_PAGE) -> dict[str, Any]:
    """Historique regroupé par série (une page), la série au téléchargement le plus récent d'abord."""
    with connect() as c:
        titles = db.series_titles(c)
        rows, total = db.job_history_series(c, offset, limit)
    items = [
        {
            'url': r['url'],
            'title': _title(titles.get(r['url']), r['url']),
            'source': source_name(r['url']),
            'count': r['count'],
            'errors': r['errors'] or 0,
            'last': r['last'],
            'last_status': r['last_status'],
        }
        for r in rows
    ]
    return {'items': items, 'total': total, 'offset': offset}


def history_of(url: str) -> list[dict[str, Any]]:
    """Tâches finies d'une série, la plus récente d'abord."""
    with connect() as c:
        title = _title(db.series_titles(c).get(url), url)
        rows = db.job_history_of(c, url)
    return [{**job_view(r), 'title': title} for r in rows]


def cancel_job(job: int) -> dict[str, JobStatus]:
    with connect() as c:
        if not db.cancel_job(c, job):
            raise NotFoundError('Tâche non active.')
    with LOCK:
        proc = PROCESSES.get(job)
    if proc is not None:
        stop_proc(proc)
    _emit_job(job)
    return {'status': JobStatus.CANCELLED}


def retry_job(job: int) -> dict[str, int]:
    """Relance une tâche interrompue, annulée ou en erreur : nouvelle tâche, mêmes options.
    Les images déjà enregistrées sont reprises par le script."""
    with connect() as c:
        row = db.get_job(c, job)
        if not row:
            raise NotFoundError('Tâche introuvable.')
        if row['status'] not in RETRYABLE_JOB_STATUSES:
            raise ConflictError('Cette tâche ne peut pas être relancée.')
        new = db.insert_job(
            c,
            row['url'],
            row['selection'],
            row['format'],
            row['lecture'],
            row['grouping'],
            row['size'],
            row['batch'],
            bool(row['replace']),
        )
    _enqueue(new)
    return {'id': new}
