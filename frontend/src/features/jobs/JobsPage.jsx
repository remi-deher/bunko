import { useEffect, useRef } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Alert, Button, Cover, EmptyState, Icon, StatusBadge, StatusStrip } from '../../components/ui/index.js';
import { ensureLibrary, libRows } from '../../state/app.js';
import { JobStatus } from '../../lib/contracts.js';
import { JOB_STATUS_LABEL, isActiveJob } from '../../lib/labels.js';
import { plural } from '../../lib/util.js';
import { dayLabel, hourOf } from './format.js';
import { history, loadHistory, openSeries, refreshHistory, toggleSeries } from './history.js';
import { JobCard, RunCard } from './JobCards.jsx';
import { askNotifications, jobs, jobsError, notifPermission, refreshJobs } from './jobs.js';

const coverOf = g => (libRows.value.find(r => r.url === g.url) || {}).cover || null;

function NotificationsControl() {
  const perm = notifPermission.value;
  if (perm === 'default') return <Button variant="secondary" icon="bell" onClick={askNotifications}>Être prévenu à la fin d’une tâche</Button>;
  if (perm === 'granted') return <p>Notifications activées : vous serez prévenu quand une tâche se termine.</p>;
  if (perm === 'denied') return <p>Notifications bloquées par le navigateur.</p>;
  return null;
}

// Une série de l’historique : en-tête cliquable (dernier téléchargement, nombre, erreurs) qui déplie ses tâches.
function HistoryGroup({ g }) {
  const open = g.url in openSeries.value, rows = openSeries.value[g.url];
  const [label, tone] = g.errors ? [plural(g.errors, 'erreur', 'erreurs'), 'err'] : JOB_STATUS_LABEL[g.last_status] || [g.last_status, 'wait'];
  const body = `history-${g.id}`;
  return (
    <div class={'job-group' + (g.errors ? ' job-group--error' : '') + (open ? ' job-group--open' : '')}>
      <button type="button" class="job-group__head" aria-expanded={String(open)} aria-controls={body} onClick={() => toggleSeries(g.url)}>
        <Cover title={g.title} src={coverOf(g)} size="xs" />
        <span class="job-group__titles">
          <b>{g.title}</b>
          <span>{g.source} · {plural(g.count, 'téléchargement', 'téléchargements')} · dernier : {dayLabel(g.last).toLowerCase()} à {hourOf({ created: g.last })}</span>
        </span>
        <StatusBadge tone={tone}>{label}</StatusBadge>
        <Icon name="chevron" class="job-group__chevron" />
      </button>
      {open && (
        <div id={body} class="job-list job-group__body">
          {rows === null ? <p class="job-group__note">Chargement…</p>
            : rows.error ? <Alert>{rows.error}</Alert>
            : rows.map(r => <JobCard key={r.id} row={r} />)}
        </div>
      )}
    </div>
  );
}

function History() {
  const h = history.value;
  if (!h.total && !h.error) return null;
  const left = (h.total || 0) - h.items.length;
  return (
    <Section id="h-hist" title="Historique" meta={h.total ? plural(h.total, 'série', 'séries') + ' · la plus récente d’abord' : null}>
      {h.error && <Alert>{h.error}</Alert>}
      <div class="job-groups">{h.items.map((g, i) => <HistoryGroup key={g.url} g={{ ...g, id: i }} />)}</div>
      {left > 0 && (
        <Button variant="secondary" onClick={() => loadHistory(false)} disabled={h.loading}>
          {h.loading ? 'Chargement…' : `Afficher plus (${plural(left, 'série restante', 'séries restantes')})`}
        </Button>
      )}
    </Section>
  );
}

export function JobsPage() {
  useEffect(() => { refreshJobs(true); ensureLibrary(); loadHistory(true); }, []);
  const rows = jobs.value;
  // Une tâche vient de finir (ou d’être relancée) : l’historique est relu.
  const finished = rows.filter(r => !isActiveJob(r)).map(r => r.id + r.status).join();
  const firstRun = useRef(true);
  useEffect(() => { if (firstRun.current) { firstRun.current = false; return; } refreshHistory(); }, [finished]);
  const running = rows.filter(r => r.status === JobStatus.RUNNING).sort((a, b) => a.id - b.id);
  const queue = rows.filter(r => r.status === JobStatus.PENDING).sort((a, b) => a.id - b.id);
  const ended = rows.filter(r => !isActiveJob(r));
  const today = ended.filter(r => r.status === JobStatus.DONE && dayLabel(r.created) === 'Aujourd’hui').length;
  const errors = ended.filter(r => r.status === JobStatus.ERROR).length;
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
  // « Voir » amène à la première série en erreur de l’historique.
  const goToErrors = e => { e.preventDefault(); document.querySelector('.job-group--error')?.scrollIntoView({ behavior: 'smooth', block: 'center' }); };
  const idle = !running.length && !queue.length;
  const hasHistory = history.value.total === null ? rows.length > 0 : history.value.total > 0;

  return (
    <Page eyebrow="Suivre" title="Téléchargements" docTitle="Téléchargements — Bunko" actions={<NotificationsControl />} description={summary}>
      {jobsError.value && <Alert>{jobsError.value}</Alert>}
      {errors > 0 && (
        <StatusStrip tone="warning" role="status" actions={<Button variant="ghost" size="sm" href="#h-hist" onClick={goToErrors}>Voir</Button>}>
          <b>{errors} {errors > 1 ? 'tâches en erreur' : 'tâche en erreur'}</b> : le livre concerné peut être manquant ou incomplet.
        </StatusStrip>
      )}
      {idle && !hasHistory && (
        <EmptyState title="Tout est calme" action={{ label: 'Choisir une série', href: '#/bibliotheque' }}>
          Les tâches apparaîtront ici dès que vous lancerez un téléchargement.
        </EmptyState>
      )}
      {idle && hasHistory && (
        <StatusStrip tone="info" role="status">Aucun téléchargement en cours. Lancez-en un depuis la fiche d’une série.</StatusStrip>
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
      <History />
    </Page>
  );
}
