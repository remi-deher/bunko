import { Button, Panel, Segmented } from '../../components/ui/index.js';
import { post } from '../../lib/api.js';
import { ChapterState } from '../../lib/contracts.js';
import { fmtDate, plural, word } from '../../lib/util.js';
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
    <Panel as="section" class="srcs" aria-labelledby="h-srcs">
      <h2 id="h-srcs">Sources</h2>
      <ul class="srcs__list">
        {members.map((m, i) => (
          <li key={m.url} class="srcs__item">
            <div class="srcs__main">
              <strong>{m.source}</strong>
              {m.url === cur.preferred && <small class="srcs__tag">Téléchargement préféré</small>}
              {i > 0 && m.url !== cur.preferred && <small class="srcs__tag">Repli n°{i}</small>}
            </div>
            <small class="srcs__meta">
              {plural(m.chapters, 'chapitre', 'chapitres')} · {downloaded(m.source)} {word(downloaded(m.source), 'téléchargé', 'téléchargés')}
              {m.updated ? ` · actualisée le ${fmtDate(m.updated)}` : ''}
            </small>
            <Button variant="secondary" size="sm" icon="external" href={m.url} target="_blank" rel="noopener noreferrer" aria-label={`Ouvrir ${m.source} sur le site`}>Site</Button>
          </li>
        ))}
      </ul>
      <fieldset class="srcs__read">
        <legend>Lire depuis</legend>
        <Segmented name="read-from" value={cur.read_from || ''} onChange={chooseRead}
          options={[{ value: '', label: 'Automatique', title: 'Fichier téléchargé, sinon aperçu de la source préférée' }, ...members.map(m => ({ value: m.url, label: m.source }))]} />
        <small class="srcs__hint">Choisit la source du lecteur pour tout le groupe. Chaque chapitre peut aussi être lu depuis une autre source avec le menu de sa ligne. Un chapitre absent de la source choisie reste lu depuis l’autre.</small>
      </fieldset>
      {error && <p class="dl__warn" role="alert">{error}</p>}
    </Panel>
  );
}
