import { memo } from 'preact/compat';
import { useEffect, useMemo, useState } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Alert, Button, EmptyState, FilterChips, Stack, StatGrid } from '../../components/ui/index.js';
import { ensureLibrary } from '../../state/app.js';
import { JobStatus } from '../../lib/contracts.js';
import { isActiveJob, isStoppedJob } from '../../lib/labels.js';
import { applyFilter, filterCounts } from '../../lib/logic.js';
import { dayLabel } from './format.js';
import { JobCard, RunCard } from './JobCards.jsx';
import { askNotifications, jobs, jobsError, notifPermission, refreshJobs } from './jobs.js';

const HISTORY_FILTERS = [
  { key: 'all', label: 'Toutes', test: () => true }, { key: 'done', label: 'Terminées', test: r => r.status === JobStatus.DONE },
  { key: 'err', label: 'Erreurs', test: r => r.status === JobStatus.ERROR }, { key: 'stop', label: 'Annulées', test: isStoppedJob },
];

function NotificationsControl() {
  const perm = notifPermission.value;
  if (perm === 'default') return <Button variant="secondary" icon="bell" onClick={askNotifications}>Être prévenu à la fin d’une tâche</Button>;
  if (perm === 'granted') return <p>Notifications activées : vous serez prévenu quand une tâche se termine.</p>;
  if (perm === 'denied') return <p>Notifications bloquées par le navigateur.</p>;
  return null;
}

// Historique regroupé par jour (mémoïsé pour ne pas redessiner pendant les rafales `job.progress`).
const History = memo(function History({ rows }) {
  const [filter, setFilter] = useState('all');
  const shown = useMemo(() => applyFilter(HISTORY_FILTERS, filter, rows), [rows, filter]);
  const days = useMemo(() => {
    const out = [];
    for (const r of shown) {
      const label = dayLabel(r.created);
      if (!out.length || out[out.length - 1].label !== label) out.push({ label, rows: [] });
      out[out.length - 1].rows.push(r);
    }
    return out;
  }, [shown]);
  return (
    <Section id="h-hist" title="Historique"
      actions={<FilterChips label="Filtrer l’historique" value={filter} onChange={setFilter}
        options={filterCounts(HISTORY_FILTERS, rows)} />}>
      {!shown.length && <EmptyState title="Rien dans ce filtre">Essayez un autre filtre.</EmptyState>}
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

  return (
    <Page eyebrow="Suivre" title="Téléchargements" docTitle="Téléchargements — Bunko" actions={<NotificationsControl />}
      description="Plusieurs tâches peuvent s’exécuter en même temps ; les autres attendent dans la file. Les images déjà enregistrées sont réutilisées à la reprise.">
      {jobsError.value && <Alert>{jobsError.value}</Alert>}
      {rows.length > 0 && (
        <StatGrid items={[
          { value: running.length, label: running.length > 1 ? 'en cours en parallèle' : 'en cours', tone: running.length ? 'hot' : undefined },
          { value: queue.length, label: 'en attente' },
          { value: today, label: today > 1 ? 'terminées aujourd’hui' : 'terminée aujourd’hui' },
          { value: errors, label: errors > 1 ? 'erreurs' : 'erreur', tone: errors ? 'bad' : undefined },
        ]} />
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
