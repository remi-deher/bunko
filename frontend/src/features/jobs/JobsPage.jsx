import { memo } from 'preact/compat';
import { useEffect, useMemo } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Alert, Button, EmptyState, Stack, StatusStrip } from '../../components/ui/index.js';
import { ensureLibrary } from '../../state/app.js';
import { JobStatus } from '../../lib/contracts.js';
import { isActiveJob, isStoppedJob } from '../../lib/labels.js';
import { dayLabel } from './format.js';
import { JobCard, RunCard } from './JobCards.jsx';
import { askNotifications, jobs, jobsError, notifPermission, refreshJobs } from './jobs.js';

function NotificationsControl() {
  const perm = notifPermission.value;
  if (perm === 'default') return <Button variant="secondary" icon="bell" onClick={askNotifications}>Être prévenu à la fin d’une tâche</Button>;
  if (perm === 'granted') return <p>Notifications activées : vous serez prévenu quand une tâche se termine.</p>;
  if (perm === 'denied') return <p>Notifications bloquées par le navigateur.</p>;
  return null;
}

// Historique regroupé par jour (mémoïsé pour ne pas redessiner pendant les rafales `job.progress`).
const History = memo(function History({ rows }) {
  const days = useMemo(() => {
    const out = [];
    for (const r of rows) {
      const label = dayLabel(r.created);
      if (!out.length || out[out.length - 1].label !== label) out.push({ label, rows: [] });
      out[out.length - 1].rows.push(r);
    }
    return out;
  }, [rows]);
  return (
    <Section id="h-hist" title="Historique" meta={`${rows.length} ${rows.length > 1 ? 'tâches' : 'tâche'}`}>
      {days.map(d => (
        <Stack key={d.label} gap={3}>
          <p class="job-day">{d.label}</p>
          <div class="job-list">{d.rows.map(r => <JobCard key={r.id} row={r} />)}</div>
        </Stack>
      ))}
    </Section>
  );
}, (prev, next) => prev.rows.length === next.rows.length && prev.rows.every((r, i) => r === next.rows[i]));

export function JobsPage() {
  useEffect(() => { refreshJobs(true); ensureLibrary(); }, []);
  const rows = jobs.value;
  const running = rows.filter(r => r.status === JobStatus.RUNNING).sort((a, b) => a.id - b.id);
  const queue = rows.filter(r => r.status === JobStatus.PENDING).sort((a, b) => a.id - b.id);
  const history = rows.filter(r => !isActiveJob(r));
  const today = history.filter(r => r.status === JobStatus.DONE && dayLabel(r.created) === 'Aujourd’hui').length;
  const errors = history.filter(r => r.status === JobStatus.ERROR).length;
  // Tâches d’un même lot : les suivantes sont rattachées visuellement à la première.
  const batchSeen = new Set();
  const linked = r => { const had = r.batch && (batchSeen.has(r.batch) || running.some(x => x.batch === r.batch)); if (r.batch) batchSeen.add(r.batch); return !!had; };

  const summary = !rows.length ? '' : (
    <span class="jobs-sum">
      {running.length > 0 && <span class="jobs-sum__live">{running.length} en cours</span>}
      <span><b>{queue.length}</b> en attente</span>
      <span><b>{today}</b> {today > 1 ? 'terminées' : 'terminée'} aujourd’hui</span>
      {errors > 0 && <span class="jobs-sum__bad">{errors} {errors > 1 ? 'erreurs' : 'erreur'}</span>}
    </span>
  );
  // « Voir » amène à la première tâche en erreur de l’historique.
  const goToErrors = e => { e.preventDefault(); document.querySelector('.job--error')?.scrollIntoView({ behavior: 'smooth', block: 'center' }); };

  return (
    <Page eyebrow="Suivre" title="Téléchargements" docTitle="Téléchargements — Bunko" actions={<NotificationsControl />} description={summary}>
      {jobsError.value && <Alert>{jobsError.value}</Alert>}
      {errors > 0 && (
        <StatusStrip tone="warning" role="status" actions={<Button variant="ghost" size="sm" href="#h-hist" onClick={goToErrors}>Voir</Button>}>
          <b>{errors} {errors > 1 ? 'tâches en erreur' : 'tâche en erreur'}</b> : le livre concerné peut être manquant ou incomplet.
        </StatusStrip>
      )}
      {!rows.length && (
        <EmptyState title="Tout est calme" action={{ label: 'Choisir une série', href: '#/bibliotheque' }}>
          Les tâches apparaîtront ici dès que vous lancerez un téléchargement.
        </EmptyState>
      )}
      {running.length > 0 && (
        <Section id="h-running" title="En cours" meta={running.length > 1 ? `${running.length} tâches en parallèle` : null}>
          <div class={'run-grid' + (running.length > 1 ? ' run-grid--multi' : '')}>
            {running.map(r => <RunCard key={r.id} row={r} compact={running.length > 1} />)}
          </div>
        </Section>
      )}
      {queue.length > 0 && (
        <Section id="h-queue" title="File d’attente" meta={`${queue.length} à venir`}>
          <div class="job-list">{queue.map((r, i) => <JobCard key={r.id} row={r} position={i + 1} linked={linked(r)} />)}</div>
        </Section>
      )}
      {history.length > 0 && <History rows={history} />}
    </Page>
  );
}
