import { useState } from 'preact/hooks';
import { Alert, Button, FilterChips, Input, Panel, Rail, Select, StatusBadge, StatusText } from '../../components/ui/index.js';
import { chapterName, chapterNumber, lowerName, matchesNumber, parseRange, splitUnits } from '../../lib/logic.js';
import { revision } from '../../lib/store.js';
import { num, plural } from '../../lib/util.js';
import { shortOf } from '../../state/app.js';
import { chapterReaderRequest, openReader, readOptions } from '../reader/reader.js';
import { chapterCounts } from './SeriesHero.jsx';
import { addToSelection, curProgress, curReadSet, current, freshList, selected, setSelection, stateOf, toggleChapter } from './store.js';

export const STATE_LABEL = {
  telecharge: ['Téléchargé', 'done'], 'en-cours': ['En cours', 'run'], 'en-attente': ['En attente', 'wait'],
  erreur: ['Erreur', 'err'], interrompu: ['Interrompu', 'err'], incertain: ['À vérifier', 'warn'], aucun: ['Nouveau', 'new'],
};
function matchesState(n, mode) {
  const s = stateOf(n).state;
  if (mode === 'new') return s === 'aucun';
  if (mode === 'done') return s === 'telecharge';
  if (mode === 'check') return ['erreur', 'interrompu', 'incertain'].includes(s);
  return true;
}

function ChapterRow({ n, checked, prog, read, tile }) {
  const cur = current.value, st = stateOf(n), [label, tone] = STATE_LABEL[st.state] || ['', 'wait'];
  const opts = readOptions(n), [pick, setPick] = useState('');
  const req = (pick && opts.find(o => o.source === pick)) || chapterReaderRequest(n);
  const local = req?.kind !== 'preview';
  const formats = st.state === 'telecharge' && st.formats && st.formats.length ? ' ' + st.formats.map(f => f.toUpperCase()).join('+') : '';
  const src = cur.group && st.state === 'telecharge' && st.source ? ' · ' + shortOf(st.source) : '';
  const open = e => openReader(req, e.currentTarget);
  return (
    <div class={'chap' + (checked ? ' chap--checked' : '') + (tile ? ' chap--tile' : '')} data-chapter={n}>
      <label class="chap__label">
        <input type="checkbox" name="chapters" value={n} checked={checked} onChange={e => toggleChapter(n, e.currentTarget.checked)} />
        <span class="chap__num">{chapterName(n)}</span>
        {prog && prog.chapter === n ? <small class="chap__meta">En cours · page {prog.page + 1}</small> : read[n] ? <small class="chap__meta">Lu</small> : null}
        {cur.group && cur.by_source[n] && (
          <span class="chap__sources">{Object.keys(cur.by_source[n]).map(s => <small key={s} class="chap__source" title={`Disponible sur ${s}`}>{shortOf(s)}</small>)}</span>
        )}
        {label && <StatusBadge tone={tone} title={st.note}>{label + formats + src}</StatusBadge>}
        {st.note && st.state !== 'telecharge' && <small class="sr-only">{st.note}</small>}
      </label>
      <span class="chap__tools">
        {opts.length > 1 && (
          <Select size="sm" class="chap__from" aria-label={`Lire le ${lowerName(n)} depuis`} value={pick || (req && req.source) || ''} onChange={e => setPick(e.currentTarget.value)}
            options={opts.map(o => ({ value: o.source, label: `${shortOf(o.source)} · ${o.local ? 'téléchargé' : 'en ligne'}` }))} />
        )}
        {req && <Button size="sm" data-reader aria-label={`${local ? 'Lire' : 'Aperçu du'} ${lowerName(n)}`} onClick={open}>{local ? 'Lire' : 'Aperçu'}</Button>}
        {cur.urls && cur.urls[n] && <Button variant="secondary" size="sm" iconOnly icon="external" class="chap__site" href={cur.urls[n]} target="_blank" rel="noopener noreferrer"
          title="Ouvrir le chapitre sur le site source" aria-label={`${chapterName(n)} sur le site source`} />}
      </span>
    </div>
  );
}

/** Sélection rapide d'une section (volumes ou chapitres) : n'agit que sur ses propres éléments, jamais sur l'autre section
 *  (un volume contient des chapitres : tout cocher dans les deux télécharge le contenu en double). */
function SectionTools({ items, visible, noun, setHint }) {
  const mine = new Set(items), others = () => [...selected.value].filter(n => !mine.has(n));
  const fresh = items.filter(n => stateOf(n).state === 'aucun');
  function selectNew() {
    setSelection([...others(), ...fresh]);
    setHint(fresh.length ? `${plural(fresh.length, `${noun[0]} nouveau sélectionné`, `${noun[1]} nouveaux sélectionnés`)}. Les éléments « à vérifier » ne sont pas inclus.` : `Aucun ${noun[0]} nouveau : tout est déjà téléchargé ou à vérifier.`);
  }
  return (
    <>
      <Button variant="secondary" size="sm" onClick={() => addToSelection(visible)}>Tout</Button>
      <Button variant="secondary" size="sm" onClick={selectNew}>Nouveaux ({fresh.length})</Button>
      <Button variant="secondary" size="sm" onClick={() => setSelection(others())}>Aucun</Button>
    </>
  );
}

/** Volumes (rail, en premier s'il y en a) et chapitres (liste en dessous) : filtres, sélection rapide, plages. */
export function ChapterPanel() {
  const cur = current.value, sel = selected.value;
  const [mode, setMode] = useState('all'), [text, setText] = useState(''), [range, setRange] = useState(''), [hint, setHint] = useState('');
  revision.value;  // chapitres lus
  const prog = curProgress(), read = curReadSet(), counts = chapterCounts(cur);
  const t = text.trim().replace(',', '.');
  const { volumes, chapters } = splitUnits(cur.chapters);
  const shown = n => matchesNumber(n, t) && matchesState(n, mode);
  const visibleVolumes = volumes.filter(shown), visibleChapters = chapters.filter(shown);
  const fresh = freshList.value, a = fresh[0], z = fresh[fresh.length - 1];
  const title = volumes.length && chapters.length ? 'Volumes et chapitres' : volumes.length ? 'Volumes' : 'Chapitres';
  const total = [volumes.length && plural(volumes.length, 'volume', 'volumes'), chapters.length && plural(chapters.length, 'chapitre', 'chapitres')].filter(Boolean).join(' · ');

  function applyRange() {
    try {
      const ranges = parseRange(range);
      const hit = chapters.filter(n => ranges.some(([x, y]) => num(n) >= x && num(n) <= y));
      if (!hit.length) { setHint('Aucun chapitre disponible dans cette plage.'); return; }
      addToSelection(hit); setHint(`${plural(hit.length, 'chapitre ajouté', 'chapitres ajoutés')} à la sélection.`);
    } catch (e) { setHint(e.message); }
  }

  return (
    <Panel as="section" class="chapters" aria-labelledby="h-prepare">
      <header class="chapters__head">
        <h2 id="h-prepare">{title}</h2>
        <span>{t || mode !== 'all' ? `${visibleVolumes.length + visibleChapters.length} affichés sur ${cur.chapters.length}` : total}</span>
      </header>
      <div class="chapters__filters">
        <FilterChips label="Filtrer par état" value={mode} onChange={setMode} options={[
          { key: 'all', label: 'Tous', count: counts.all }, { key: 'new', label: 'Nouveaux', count: counts.new },
          { key: 'done', label: 'Téléchargés', count: counts.done }, { key: 'check', label: 'À vérifier', count: counts.check },
        ]} />
        <div class="chapters__num">
          <label for="filter" class="sr-only">Filtrer par numéro</label>
          <Input size="sm" id="filter" type="search" inputMode="decimal" placeholder="Numéro" value={text} onInput={e => setText(e.currentTarget.value)} />
        </div>
      </div>
      {fresh.length > 0 && (
        <Alert tone="fresh" role="status" action={<Button size="sm" onClick={() => { setSelection(fresh); freshList.value = []; setHint('Éléments ajoutés sélectionnés.'); }}>
          {a === z ? `Sélectionner ${chapterNumber(a)}` : `Sélectionner ${chapterNumber(a)} à ${chapterNumber(z)}`}</Button>}>
          {plural(fresh.length, 'élément ajouté', 'éléments ajoutés')} depuis votre dernière visite ({a === z ? chapterName(a) : `${chapterName(a)} à ${chapterName(z)}`}).
        </Alert>
      )}
      <StatusText>{hint}</StatusText>
      {volumes.length > 0 && (
        <section class="chapters__section" aria-labelledby="h-volumes">
          <header class="chapters__sub">
            <h3 id="h-volumes">Volumes</h3>
            <div class="chapters__tools"><SectionTools items={volumes} visible={visibleVolumes} noun={['volume', 'volumes']} setHint={setHint} /></div>
          </header>
          {visibleVolumes.length > 0
            ? <Rail label="Volumes disponibles" itemWidth="260px">
              {visibleVolumes.map(n => <ChapterRow key={n} n={n} checked={sel.has(n)} prog={prog} read={read} tile />)}
            </Rail>
            : <p class="chapters__none">Aucun volume ne correspond à ce filtre.</p>}
        </section>
      )}
      {chapters.length > 0 && (
        <section class="chapters__section" aria-labelledby="h-chapitres">
          <header class="chapters__sub">
            <h3 id="h-chapitres">Chapitres</h3>
            <div class="chapters__tools">
              <SectionTools items={chapters} visible={visibleChapters} noun={['chapitre', 'chapitres']} setHint={setHint} />
              <div class="chapters__range">
                <label for="range">Plage</label>
                <Input size="sm" id="range" inputMode="decimal" placeholder="1-20, 25" value={range} onInput={e => setRange(e.currentTarget.value)}
                  onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); applyRange(); } }} />
                <Button variant="secondary" size="sm" onClick={applyRange}>Ajouter</Button>
              </div>
            </div>
          </header>
          <fieldset class="chapters__box">
            <legend class="sr-only">Chapitres disponibles</legend>
            <div class="chapters__list">
              {visibleChapters.map(n => <ChapterRow key={n} n={n} checked={sel.has(n)} prog={prog} read={read} />)}
              {!visibleChapters.length && <p class="chapters__none">Aucun chapitre ne correspond à ce filtre.</p>}
            </div>
          </fieldset>
        </section>
      )}
    </Panel>
  );
}
