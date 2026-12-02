import { Button, MediaCard, ProgressBar, StatusBadge, Tag, TagList } from '../../components/ui/index.js';
import { libRows } from '../../state/app.js';
import { seriesLink } from '../../state/router.js';
import { chapterNumber, isVolume } from '../../lib/logic.js';
import { plural } from '../../lib/util.js';
import { JobStatus } from '../../lib/contracts.js';
import { JOB_STATUS_LABEL, isStoppedJob } from '../../lib/labels.js';
import { etaText, fractionOf, hourOf, jobSummary, lastError } from './format.js';
import { jobAction } from './jobs.js';
import { useState } from 'preact/hooks';
import './jobs.css';

const coverOf = row => (libRows.value.find(r => r.url === row.url) || {}).cover || null;

/** Tâche en cours : grande carte sombre avec barre de progression. */
export function RunCard({ row, compact }) {
  const p = row.progress || {}, frac = fractionOf(row), pct = frac === null ? null : Math.round(frac * 100);
  const eta = frac === null ? '' : etaText(row, frac);
  return (
    <MediaCard tone="dark" cover={{ title: row.title, src: coverOf(row) }} coverSize={compact ? 'sm' : 'lg'} title={row.title} href={seriesLink(row.url)}
      eyebrow={<span class="live">En cours</span>}
      tags={<TagList><Tag tone="dark">{row.source}</Tag><span class="job-id">n°{row.id}</span></TagList>}
      actions={<Button variant="outline-dark" size="sm" title="Les images déjà enregistrées sont conservées." onClick={() => jobAction('cancel', row.id)}>Annuler</Button>}>
      <p>{jobSummary(row)}</p>
      <ProgressBar size="lg" tone="brand" value={pct} minVisible={3} label={pct === null ? 'Progression inconnue' : `Progression estimée : ${pct} %`} />
      <div class="run-nums">
        {frac === null
          ? <span>Préparation…</span>
          : <>
            <span>{isVolume(p.chapter) ? 'Volume' : 'Chapitre'} <b>{chapterNumber(p.chapter)}</b> ({Math.min(p.started, row.chapter_count)} sur {row.chapter_count}){p.image ? ` · image ${p.image}/${p.images}` : ''}</span>
            <span><b>{pct} %</b>{eta && ' · ' + eta}</span>
          </>}
      </div>
    </MediaCard>
  );
}

// Détails techniques : leur ouverture est mémorisée pendant la session (la liste se redessine souvent).
const openDetails = new Set();
function Details({ row }) {
  const [open, setOpen] = useState(openDetails.has(row.id));
  return (
    <details class="job-details" open={open} onToggle={e => { const o = e.currentTarget.open; o ? openDetails.add(row.id) : openDetails.delete(row.id); setOpen(o); }}>
      <summary>Détails techniques</summary>
      <pre>{row.detail}</pre>
    </details>
  );
}

/** Tâche en attente ou terminée : carte compacte. */
export function JobCard({ row, position, linked }) {
  const [label, tone] = JOB_STATUS_LABEL[row.status] || [row.status, 'wait'];
  const actions = [];
  if (row.status === JobStatus.PENDING) actions.push(<Button key="cancel" variant="secondary" size="sm" title="Retirer cette tâche de la file." onClick={() => jobAction('cancel', row.id)}>Annuler</Button>);
  if (isStoppedJob(row)) actions.push(<Button key="resume" size="sm" icon="play" onClick={() => jobAction('retry', row.id)}>Reprendre</Button>);
  if (row.status === JobStatus.ERROR) actions.push(<Button key="retry" size="sm" icon="refresh" onClick={() => jobAction('retry', row.id)}>Réessayer</Button>);
  if (row.status === JobStatus.DONE) actions.push(<Button key="books" variant="secondary" size="sm" href={seriesLink(row.url)}>Voir les livres</Button>);
  const err = row.status === JobStatus.ERROR ? lastError(row) : '';
  return (
    <MediaCard density="compact" class={'job' + (row.status === JobStatus.ERROR ? ' job--error' : '') + (linked ? ' job--linked' : '')}
      leading={position && <span class="job-pos" title="Position dans la file">{position}</span>}
      cover={{ title: row.title, src: coverOf(row) }} coverSize="xs" title={<a href={seriesLink(row.url)}>{row.title}</a>}
      tags={<TagList><Tag>{row.source}</Tag><span class="job-id">n°{row.id} · {hourOf(row)}</span></TagList>}
      aside={<StatusBadge tone={tone}>{label}</StatusBadge>}
      actions={actions.length ? actions : null}>
      <p>{jobSummary(row)}</p>
      {row.status === JobStatus.PENDING && <p>Dans la file, démarrera dès qu’une place se libère.</p>}
      {row.status === JobStatus.DONE && <p>{plural(row.chapter_count, 'chapitre traité', 'chapitres traités')}.</p>}
      {isStoppedJob(row) && <p>Les images déjà enregistrées sont conservées. Aucun livre incomplet n’a été créé pour la suite.</p>}
      {row.status === JobStatus.ERROR && <p class="job-error">La tâche ne s’est pas terminée correctement{err ? ' : ' + err : '.'} Le livre concerné peut être manquant ou incomplet ; consultez les détails.</p>}
      {row.detail && <Details row={row} />}
    </MediaCard>
  );
}
