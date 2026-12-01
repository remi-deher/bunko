import { Button, MediaCard, Tag, TagList } from '../../components/ui/index.js';
import { pending } from '../../state/app.js';
import { groupLink, seriesLink } from '../../state/router.js';
import { addAndGroup, addToLibrary, adding, countText, isAdding } from './add.js';

/** Une source d’un résultat : son nombre de chapitres, son état, et « Ajouter » ou « Ouvrir ». */
function SourceRow({ item, row }) {
  const state = adding.value[item.url], running = state === 'running', grouped = row && row.group_id;
  const count = countText(item, row);
  return (
    <li class="result__src">
      <span class="result__src-name">{item.source}</span>
      {count && <span class="result__src-count">{count}</span>}
      {row && <Tag tone="ok">{grouped ? '✓ Groupée' : '✓ En bibliothèque'}</Tag>}
      <span class="result__src-actions">
        {!row && <Button size="sm" disabled={isAdding()} onClick={() => addToLibrary(item)} aria-label={`Ajouter ${item.title} (${item.source}) à la bibliothèque`}>{running ? 'Ajout…' : 'Ajouter'}</Button>}
        <Button size="sm" variant="secondary" href={grouped ? groupLink(row.group_id) : seriesLink(item.url)}
          aria-label={`${row ? 'Ouvrir' : 'Voir'} la fiche de ${item.title} (${item.source})`} onClick={() => { pending.title = item.title; }}>
          {grouped ? 'Fiche unifiée' : row ? 'Ouvrir' : 'Voir la fiche'}
        </Button>
      </span>
      {state && !running && <small class="result__src-error" role="alert">{state}</small>}
    </li>
  );
}

/** Résultat de recherche : une série (éventuellement trouvée sur plusieurs sources) et ses sources. */
export function ResultCard({ group: g, index }) {
  const { sources, inLib } = g, multi = sources.length > 1, known = inLib.some(Boolean);
  const groupIds = new Set(inLib.map(r => r && r.group_id).filter(Boolean));
  const oneEach = g.items.length === sources.length;  // une fiche par source : rassemblement possible
  const canGroup = multi && oneEach && !groupIds.size;
  const cover = (g.items.find(i => i.cover) || {}).cover;
  return (
    <MediaCard class="result" style={{ animationDelay: Math.min(index, 12) * 40 + 'ms' }} highlight={multi}
      cover={{ title: g.title, src: cover }} title={g.title}
      tags={<TagList>
        {sources.map(s => <Tag key={s}>{s}</Tag>)}
        {multi && <Tag tone="ok">✓ Sur plusieurs sources</Tag>}
        {known && groupIds.size > 0 && <Tag tone="ok">✓ Groupée dans votre bibliothèque</Tag>}
      </TagList>}
      actions={canGroup && (
        <Button size="sm" variant={known ? 'secondary' : 'primary'} disabled={isAdding()} onClick={() => addAndGroup(g.items)}>
          {inLib.every(Boolean) ? 'Rassembler' : `Ajouter les ${g.items.length} et rassembler`}
        </Button>
      )}>
      <ul class="result__srcs">{g.items.map((item, i) => <SourceRow key={item.url} item={item} row={inLib[i]} />)}</ul>
    </MediaCard>
  );
}
