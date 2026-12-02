import { signal } from '@preact/signals';
import { api, post } from '../../lib/api.js';
import { emit, on } from '../../lib/bus.js';
import { sseConnected } from '../../lib/sse.js';
import { activeJobs, attention } from '../../state/app.js';
import { EventType, JobStatus } from '../../lib/contracts.js';
import { isActiveJob as isActive } from '../../lib/labels.js';
import { forgetEta, jobSummary } from './format.js';

/* ---------- File de téléchargements : liste à jour par SSE, avec relève par interrogation si le flux est coupé ---------- */
export const jobs = signal([]);
export const jobsError = signal('');
let lastSig = '', pollTimer = null, started = false, progressRaf = 0;
const pendingProgress = new Map();

function schedulePoll(ms) {
  clearTimeout(pollTimer); pollTimer = null;
  if (ms > 0) pollTimer = setTimeout(() => { pollTimer = null; if (!document.hidden) refreshJobs(false); }, ms);
}

function publish(rows, updateSig = false) {
  jobs.value = rows;
  if (updateSig) lastSig = JSON.stringify(rows);
  activeJobs.value = rows.filter(isActive).length;
  forgetEta(new Set(rows.filter(r => r.status === JobStatus.RUNNING).map(r => r.id)));
}

export async function refreshJobs(force) {
  try {
    const rows = await api('/api/jobs');
    jobsError.value = '';
    const prev = jobs.value, sig = JSON.stringify(rows);
    if (sig !== lastSig || force) {
      const hadActive = prev.some(isActive);
      const finished = prev.length ? rows.filter(r => { const o = prev.find(x => x.id === r.id); return o && o.status !== r.status && [JobStatus.DONE, JobStatus.ERROR, JobStatus.INTERRUPTED].includes(r.status); }) : [];
      for (const r of finished.filter(r => r.status !== JobStatus.INTERRUPTED)) notifyDone(r);
      lastSig = sig;
      publish(rows, false);
      if (hadActive || finished.length) emit('series:refresh');
    }
    schedulePoll(rows.some(isActive) && !sseConnected.value ? 3000 : 0);
  } catch (err) {
    jobsError.value = 'Impossible d’actualiser la file : ' + err.message;
    if (jobs.value.some(isActive) && !sseConnected.value) schedulePoll(5000);
  }
}

export async function jobAction(path, id) {
  try { await post(`/api/jobs/${id}/${path}`); } catch (e) { jobsError.value = e.message; }
  refreshJobs(true);
}

function applyJobEvent(row) {
  pendingProgress.delete(row.id);
  const prevRows = jobs.value, idx = prevRows.findIndex(x => x.id === row.id), prev = idx >= 0 ? prevRows[idx] : null;
  const next = idx >= 0 ? prevRows.map((x, i) => i === idx ? row : x) : [row, ...prevRows];
  next.sort((a, b) => b.id - a.id);
  if (next.length > 100) next.length = 100;
  jobsError.value = '';
  publish(next, false);
  if (prev && prev.status !== row.status && [JobStatus.DONE, JobStatus.ERROR].includes(row.status)) notifyDone(row);
  if (!prev || prev.status !== row.status) emit('series:refresh');
}

function flushJobProgress() {
  progressRaf = 0;
  if (!pendingProgress.size) return;
  const updates = new Map(pendingProgress);
  pendingProgress.clear();
  const rows = jobs.value;
  let missing = false, changed = false;
  const next = rows.map(r => {
    const ev = updates.get(r.id);
    if (!ev) return r;
    changed = true;
    return { ...r, progress: ev.progress || {}, detail: ev.detail || '' };
  });
  for (const id of updates.keys()) {
    if (!rows.some(x => x.id === id)) { missing = true; break; }
  }
  if (changed) publish(next, false);
  if (missing) refreshJobs(false);
}

function applyJobProgress(ev) {
  pendingProgress.set(ev.id, ev);
  if (progressRaf) return;
  if (typeof requestAnimationFrame === 'function') progressRaf = requestAnimationFrame(flushJobProgress);
  else flushJobProgress();
}

/* ---------- Notifications du navigateur ---------- */
export const notifPermission = signal(typeof Notification === 'undefined' ? 'unsupported' : Notification.permission);
export async function askNotifications() {
  try { await Notification.requestPermission(); } catch { /* ignoré */ }
  notifPermission.value = Notification.permission;
}
function notifyDone(row) {
  if (!document.hidden) return;
  attention.value = true;
  if (notifPermission.value !== 'granted') return;
  const ok = row.status === JobStatus.DONE;
  try { new Notification(ok ? 'Téléchargement terminé' : 'Téléchargement en erreur', { body: `${row.title} · ${jobSummary(row)}` }); } catch { /* notification refusée */ }
}

export function startJobs() {
  if (started) return;
  started = true;
  on('jobs:refresh', () => refreshJobs(true));
  on(EventType.JOB_UPDATED, applyJobEvent);
  on(EventType.JOB_PROGRESS, applyJobProgress);
  on('sse:open', () => { schedulePoll(0); refreshJobs(false); });
  on('sse:down', () => { if (jobs.value.some(isActive)) schedulePoll(3000); });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && jobs.value.some(isActive) && !sseConnected.value) refreshJobs(false);
  });
  refreshJobs(true);
}
