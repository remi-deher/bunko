import { Button, MediaCard, Tag, TagList } from '../../components/ui/index.js';
import { pending } from '../../state/app.js';
import { groupLink, seriesLink } from '../../state/router.js';

/** Résultat de recherche : une série (éventuellement trouvée sur plusieurs sources) et ses liens d’ouverture. */
export function ResultCard({ group: g, index }) {
  const { sources, inLib } = g, multi = sources.length > 1, known = inLib.some(Boolean);
  const groupIds = new Set(inLib.map(r => r && r.group_id).filter(Boolean));
  let actions;
  if (groupIds.size === 1 && inLib.every(r => r && r.group_id)) {  // toutes les fiches sont dans le même groupe : une seule entrée
    actions = <Button size="sm" variant="secondary" href={groupLink([...groupIds][0])} aria-label={`Ouvrir la fiche unifiée de ${g.title}`}>Ouvrir la fiche unifiée</Button>;
  } else {
    actions = g.items.map((item, i) => {
      const grouped = inLib[i] && inLib[i].group_id;
      const text = grouped ? `${item.source} (fiche unifiée)` : multi ? `Ouvrir sur ${item.source}` : known ? 'Ouvrir la fiche' : 'Voir la fiche';
      return (
        <Button key={item.url} size="sm" variant={known ? 'secondary' : 'primary'} href={grouped ? groupLink(grouped) : seriesLink(item.url)}
          aria-label={`Ouvrir la fiche de ${item.title} (${item.source})`} onClick={() => { pending.title = item.title; }}>{text}</Button>
      );
    });
  }
  return (
    <MediaCard class="result" style={{ animationDelay: Math.min(index, 12) * 40 + 'ms' }} highlight={multi}
      cover={{ title: g.title }} title={g.title}
      tags={<TagList>
        {sources.map(s => <Tag key={s}>{s}</Tag>)}
        {multi && <Tag tone="ok">✓ Sur plusieurs sources</Tag>}
        {known && <Tag tone="ok">{groupIds.size ? '✓ Groupée dans votre bibliothèque' : '✓ Dans votre bibliothèque'}</Tag>}
      </TagList>}
      actions={actions} />
  );
}
