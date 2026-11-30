"""Tâches de téléchargement : file d'attente, exécution en série dans un sous-processus, annulation."""

import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from rayon.config import ROOT
from rayon.db import connect
from rayon.download.progress import PREFIX, apply_event
from rayon.errors import AppError
from rayon.naming import num
from rayon.processes import child_env
from rayon.services.groups import group_detail
from rayon.services.library import canon, source_name

QUEUE = queue.Queue()
PROCESSES = {}
LOCK = threading.Lock()


def script_cmd():
    """Commande du téléchargeur : MANGA_SCRIPT (tests) ou le module rayon.download."""
    script = os.environ.get('MANGA_SCRIPT')
    return [str(Path(script))] if script else ['-m', 'rayon.download']


def _run(job):
    with connect() as c:
        row = c.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()
        if not row or row['status'] != 'en attente':
            return
        c.execute("UPDATE jobs SET status='en cours' WHERE id=?", (job,))
    args = [
        sys.executable,
        '-u',
        *script_cmd(),
        row['url'],
        '--selection',
        row['selection'],
        '--format',
        row['format'],
        '--lecture',
        row['lecture'],
        '--regroupement',
        row['grouping'],
        '--progress-json',
    ]
    if row['size']:
        args += ['--taille-lot', str(row['size'])]
    p = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=ROOT, env=child_env(), start_new_session=True
    )
    with LOCK:
        PROCESSES[job] = p
        with connect() as c:
            current = c.execute('SELECT status FROM jobs WHERE id=?', (job,)).fetchone()['status']
        if current == 'annulé':
            os.killpg(p.pid, signal.SIGTERM)
    lines = []
    progress = {}
    for line in p.stdout:
        line = line.rstrip()
        if line.startswith(PREFIX):  # événement structuré : alimente la progression, pas le journal
            try:
                apply_event(progress, json.loads(line[len(PREFIX) :]))
            except ValueError:
                pass
        else:
            lines = (lines + [line])[-40:]
        with connect() as c:
            c.execute('UPDATE jobs SET detail=?,progress=? WHERE id=?', ('\n'.join(lines), json.dumps(progress), job))
    code = p.wait()
    with connect() as c:
        status = c.execute('SELECT status FROM jobs WHERE id=?', (job,)).fetchone()['status']
        if status != 'annulé':
            c.execute('UPDATE jobs SET status=? WHERE id=?', ('terminé' if code == 0 else 'erreur', job))


def work():
    """Boucle du thread d'exécution : une tâche à la fois."""
    while True:
        job = QUEUE.get()
        try:
            _run(job)
        except Exception as e:
            with connect() as c:
                c.execute("UPDATE jobs SET status='erreur',detail=? WHERE id=?", (str(e), job))
        finally:
            with LOCK:
                PROCESSES.pop(job, None)
            QUEUE.task_done()


def start_worker():
    threading.Thread(target=work, daemon=True).start()


def create_job(b):
    """Crée une tâche pour une série, ou (si `b.group`) une tâche par source d'un groupe."""
    if (
        b.format not in ('cbz', 'pdf', 'les-deux')
        or b.lecture not in ('manga', 'webtoon')
        or b.grouping not in ('chapitre', 'ensemble', 'lots')
        or (b.grouping == 'lots' and (b.size is None or not 1 <= b.size <= 1000))
    ):
        raise AppError(400, 'Options invalides.')
    if any(not re.fullmatch(r'\d+(?:\.\d+)?', x) for x in b.chapters + b.redo):
        raise AppError(400, 'Numéro de chapitre invalide.')
    if b.group is not None:
        return add_group_jobs(b)
    if not b.url:
        raise AppError(400, 'Indiquez une série ou un groupe.')
    url = canon(b.url)
    with connect() as c:
        row = c.execute('SELECT chapters FROM series WHERE url=?', (url,)).fetchone()
        if not row or not set(b.chapters).issubset(set(json.loads(row['chapters']))):
            raise AppError(400, 'Actualisez la liste des chapitres avant de télécharger.')
        chapters = sorted(dict.fromkeys(b.chapters), key=num)
        cur = c.execute(
            'INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created) VALUES(?,?,?,?,?,?,?,?)',
            (
                url,
                ','.join(chapters),
                b.format,
                b.lecture,
                b.grouping,
                b.size if b.grouping == 'lots' else None,
                'en attente',
                time.time(),
            ),
        )
        job = cur.lastrowid
    QUEUE.put(job)
    return {'id': job}


def plan_group_download(gid, chapters, prefer, redo):
    """Répartit les chapitres entre les sources d'un groupe : source préférée d'abord, repli sur l'autre.
    Un chapitre déjà téléchargé (quelle que soit la source) est ignoré, sauf s'il est demandé en `redo` : il est alors
    pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré."""
    d = group_detail(gid)
    lists = {m['url']: set(m['chapter_list']) for m in d['members']}
    src = {m['url']: m['source'] for m in d['members']}
    if prefer is not None and prefer not in lists:
        raise AppError(400, 'Cette source ne fait pas partie du groupe.')
    first = prefer or d['preferred']
    order = [first] + [u for u in lists if u != first]
    union = set(d['chapters'])
    redo = set(redo)
    plan = {}
    skipped = []
    for ch in sorted(set(chapters), key=num):
        if ch not in union:
            raise AppError(400, 'Actualisez la liste des chapitres avant de télécharger.')
        st = d['states'][ch]
        cands = [u for u in order if ch in lists[u]]
        if st['state'] in ('en-cours', 'en-attente'):
            skipped.append({'chapter': ch, 'reason': 'déjà dans une tâche active'})
            continue
        if st['state'] == 'telecharge':
            if ch not in redo:
                skipped.append({'chapter': ch, 'reason': f'déjà téléchargé ({st["source"]})'})
                continue
            cands = [u for u in cands if st['per_source'].get(src[u]) != 'telecharge']
            if not cands:
                skipped.append({'chapter': ch, 'reason': 'déjà téléchargé, aucune autre source'})
                continue
        plan.setdefault(cands[0], []).append(ch)
    return plan, skipped, order


def add_group_jobs(b):
    plan, skipped, order = plan_group_download(b.group, b.chapters, canon(b.prefer) if b.prefer else None, b.redo)
    if not plan:
        raise AppError(409, 'Rien à télécharger : les chapitres sélectionnés sont déjà téléchargés ou dans une tâche active.')
    batch = os.urandom(4).hex()
    ids = []
    with connect() as c:
        for u in order:  # un job par source ; les jobs d'un même lot partagent `batch`
            if u in plan:
                ids.append(
                    c.execute(
                        'INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created,batch) VALUES(?,?,?,?,?,?,?,?,?)',
                        (
                            u,
                            ','.join(sorted(plan[u], key=num)),
                            b.format,
                            b.lecture,
                            b.grouping,
                            b.size if b.grouping == 'lots' else None,
                            'en attente',
                            time.time(),
                            batch,
                        ),
                    ).lastrowid
                )
    for i in ids:
        QUEUE.put(i)
    return {
        'id': ids[0],
        'ids': ids,
        'batch': batch,
        'plan': {u: sorted(plan[u], key=num) for u in order if u in plan},
        'skipped': skipped,
    }


def job_view(row):
    d = dict(row)
    d['source'] = source_name(d['url'])
    d['chapter_count'] = len(d['selection'].split(','))
    try:
        d['progress'] = json.loads(d['progress']) if d['progress'] else {}
    except ValueError:
        d['progress'] = {}
    return d


def list_jobs():
    with connect() as c:
        titles = {r['url']: r['title'] for r in c.execute('SELECT url,title FROM series')}
        out = [job_view(x) for x in c.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT 100')]
    for d in out:
        d['title'] = titles.get(d['url']) or d['url']
    return out


def cancel_job(job):
    with connect() as c:
        cur = c.execute("UPDATE jobs SET status='annulé' WHERE id=? AND status IN ('en attente','en cours')", (job,))
        if not cur.rowcount:
            raise AppError(404, 'Tâche non active.')
    with LOCK:
        if job in PROCESSES:
            os.killpg(PROCESSES[job].pid, signal.SIGTERM)
    return {'status': 'annulé'}


def retry_job(job):
    """Relance une tâche interrompue, annulée ou en erreur : nouvelle tâche, mêmes options.
    Les images déjà enregistrées sont reprises par le script."""
    with connect() as c:
        row = c.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()
        if not row:
            raise AppError(404, 'Tâche introuvable.')
        if row['status'] not in ('interrompu', 'annulé', 'erreur'):
            raise AppError(409, 'Cette tâche ne peut pas être relancée.')
        cur = c.execute(
            'INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created) VALUES(?,?,?,?,?,?,?,?)',
            (
                row['url'],
                row['selection'],
                row['format'],
                row['lecture'],
                row['grouping'],
                row['size'],
                'en attente',
                time.time(),
            ),
        )
        new = cur.lastrowid
    QUEUE.put(new)
    return {'id': new}
