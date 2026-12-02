import { Button, Panel, Segmented, Tag } from '../../components/ui/index.js';
import { post } from '../../lib/api.js';
import { ChapterState } from '../../lib/contracts.js';
import { fmtDate, plural, word } from '../../lib/util.js';
import { removeMember } from './groups.js';
import { current, reloadCurrent } from './store.js';
import { useState } from 'preact/hooks';

/** Fiche unifiée : une ligne par source (lien, chapitres, fichiers, dernière actualisation) et la source de lecture. */
export function SourcesPanel() {
  const cur = current.value, [error, setError] = useState('');
  if (!cur || !cur.group) return null;
  const members = cur.order.map(u => cur.members.find(m => m.url === u)).filter(Boolean);
  const downloaded = source => cur.chapters.filter(n => (cur.by_source[n] || {})[source]?.state === ChapterState.DOWNLOADED).length;
  async function chooseRead(value) {
    try { setError(''); await post(`/api/groups/${cur.id}/read-source`, { url: value || null }); await reloadCurrent(); }
    catch (err) { setError(err.message); }
  }
  return (
    <Panel as="section" class="srcs" padding="none" aria-labelledby="h-srcs">
      <header class="srcs__head">
        <h2 id="h-srcs">Sources</h2>
        <fieldset class="srcs__read">
          <legend>Lire depuis</legend>
          <Segmented name="read-from" value={cur.read_from || ''} onChange={chooseRead}
            options={[{ value: '', label: 'Automatique', title: 'Fichier téléchargé, sinon aperçu de la source préférée' }, ...members.map(m => ({ value: m.url, label: m.source }))]} />
        </fieldset>
      </header>
      <ul class="srcs__list">
        {members.map((m, i) => (
          <li key={m.url} class="srcs__item">
            <div class="srcs__main">
              <strong>{m.source}</strong>
              {m.url === cur.preferred && <Tag tone="outline">Téléchargement préféré</Tag>}
              {i > 0 && m.url !== cur.preferred && <Tag tone="outline">Repli n°{i}</Tag>}
              <small class="srcs__meta">
                {plural(m.chapters, 'chapitre', 'chapitres')} · {downloaded(m.source)} {word(downloaded(m.source), 'téléchargé', 'téléchargés')}
                {m.updated ? ` · actualisée le ${fmtDate(m.updated)}` : ''}
              </small>
            </div>
            <div class="srcs__tools">
              <Button variant="secondary" size="sm" icon="external" href={m.url} target="_blank" rel="noopener noreferrer" aria-label={`Ouvrir ${m.source} sur le site`}>Site</Button>
              {cur.members.length > 2 && <Button variant="ghost" size="sm" title={`Retirer la fiche ${m.source} du groupe (rien n’est supprimé)`} aria-label={`Retirer la fiche ${m.source} du groupe`} onClick={() => removeMember(cur, m)}>Retirer</Button>}
            </div>
          </li>
        ))}
      </ul>
      <small class="srcs__hint">Choisit la source du lecteur pour tout le groupe ; chaque chapitre peut aussi être lu depuis une autre source avec le menu de sa ligne.</small>
      {error && <p class="dl__warn" role="alert">{error}</p>}
    </Panel>
  );
}
