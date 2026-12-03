import { useEffect, useState } from 'preact/hooks';
import { Button, Dialog, Field, Input, Segmented, Select, StatusText, ask } from '../../components/ui/index.js';
import { api, post, put, withQuery } from '../../lib/api.js';
import { plural } from '../../lib/util.js';
import { reloadCurrent } from './store.js';
import './MetadataDialog.css';

const SERIES_FIELDS = [['Series', 'Titre de la série', 200], ['Writer', 'Auteur', 200], ['Penciller', 'Dessinateur', 200],
  ['Publisher', 'Éditeur', 200], ['Genre', 'Genres (séparés par des virgules)', 500], ['LanguageISO', 'Langue (code, par exemple fr)', 11]];
const BOOK_FIELDS = [['Title', 'Titre', 200], ['Number', 'Numéro', 10], ['Year', 'Année', 4], ['Writer', 'Auteur', 200]];
const DIRECTIONS = [{ value: '', label: 'Automatique (celui du téléchargement)' }, { value: 'No', label: 'Webtoon' }, { value: 'YesAndRightToLeft', label: 'Manga, de droite à gauche' }];
const TABS = [{ value: 'series', label: 'Série' }, { value: 'book', label: 'Livre' }, { value: 'xml', label: 'Aperçu XML' }];
const EMPTY = { series: Object.fromEntries([...SERIES_FIELDS.map(f => [f[0], '']), ['Summary', ''], ['Manga', '']]), book: Object.fromEntries([...BOOK_FIELDS.map(f => [f[0], '']), ['Summary', '']]) };

function Text({ id, label, value, placeholder, max, onInput, wide, area }) {
  const props = { id, value, placeholder, maxLength: max, onInput: e => onInput(e.currentTarget.value) };
  return (
    <div class={wide ? 'meta__wide' : undefined}>
      <Field label={label} for={id}>{area ? <textarea class="input meta__area" rows={3} {...props} /> : <Input {...props} />}</Field>
    </div>
  );
}

/** Retouches du ComicInfo.xml d’une fiche : par série, par livre, aperçu et report sur les CBZ existants. */
export function MetadataDialog({ target, onClose }) {
  const [data, setData] = useState(null), [tab, setTab] = useState('series'), [name, setName] = useState('');
  const [series, setSeries] = useState(EMPTY.series), [books, setBooks] = useState({}), [changed, setChanged] = useState({});
  const [xml, setXml] = useState(''), [status, setStatus] = useState(''), [busy, setBusy] = useState(false);
  const url = target?.url;

  useEffect(() => {
    if (!url) return;
    let live = true;
    setData(null); setTab('series'); setStatus(''); setBooks({}); setChanged({});
    api(withQuery('/api/metadata', { url })).then(d => {
      if (!live) return;
      setData(d); setSeries({ ...EMPTY.series, ...d.fields }); setName(d.books[0]?.name || '');
    }).catch(err => live && setStatus(err.message));
    return () => { live = false; };
  }, [url]);

  const entry = data?.books.find(b => b.name === name);
  const book = { ...EMPTY.book, ...(books[name] || entry?.fields) };

  useEffect(() => {
    if (tab !== 'xml' || !entry) return;
    let live = true;
    setXml('Chargement…');
    post('/api/metadata/preview', { url, name, series, book }).then(r => live && setXml(r.xml)).catch(err => live && setXml(err.message));
    return () => { live = false; };
  }, [tab, name, data]);

  const editSeries = (key, value) => { setSeries({ ...series, [key]: value }); setChanged({ ...changed, '': true }); setStatus(''); };
  const editBook = (key, value) => { setBooks({ ...books, [name]: { ...book, [key]: value } }); setChanged({ ...changed, [name]: true }); setStatus(''); };

  async function save() {
    let d = data;
    if (changed['']) d = await put('/api/metadata/series', { url, fields: series });
    for (const n of Object.keys(changed).filter(Boolean)) d = await put('/api/metadata/book', { url, name: n, fields: books[n] });
    setData(d); setChanged({}); setBooks({});
  }
  async function run(action) {
    setBusy(true); setStatus('');
    try { await action(); } catch (err) { setStatus(err.message); }
    setBusy(false);
  }
  const submit = e => { e.preventDefault(); run(async () => { await save(); setStatus('Enregistré dans Bunko. Les fichiers existants ne changent pas.'); }); };
  async function apply() {
    const n = data.books.length;
    const r = await ask({
      title: 'Appliquer aux livres existants ?', ok: 'Réécrire',
      text: `Vos retouches sont enregistrées, puis le ComicInfo.xml de ${plural(n, 'fichier CBZ', 'fichiers CBZ')} est réécrit. Les images ne sont pas retéléchargées.`,
    });
    if (!r.ok) return;
    run(async () => {
      await save();
      const res = await post('/api/metadata/apply', { url });
      setStatus(`${plural(res.updated, 'livre mis à jour', 'livres mis à jour')}${res.failed.length ? ` ; échec pour ${res.failed.join(', ')}` : ''}. Actualisez les métadonnées dans Komga ou Kavita.`);
      reloadCurrent();
    });
  }
  const reset = () => { setBooks({ ...books, [name]: EMPTY.book }); setChanged({ ...changed, [name]: true }); setStatus('Valeurs automatiques rétablies : enregistrez pour confirmer.'); };

  const picker = data?.books.length > 0 && (
    <Field label="Livre" for="meta-book">
      <Select id="meta-book" class="select--full" value={name} onChange={e => setName(e.currentTarget.value)}
        options={data.books.map(b => ({ value: b.name, label: b.name }))} />
    </Field>
  );
  const noBook = <p>Aucun livre CBZ pour l’instant. Les retouches de la série seront reprises dans les prochains.</p>;
  // Valeur affichée en grisé quand le champ est vide : celle de la série, sinon la valeur automatique.
  const inherited = key => (key === 'Writer' || key === 'Summary' ? series[key] : entry?.defaults[key]) || 'Non renseigné';

  return (
    <Dialog open={!!target} onClose={onClose} size="lg" as="form" onSubmit={submit} title={`Métadonnées${target?.source ? ` · ${target.source}` : ''}`}
      footer={<>
        <Button variant="ghost" onClick={onClose}>Fermer</Button>
        {tab === 'book' && entry && <Button variant="ghost" onClick={reset}>Rétablir l’automatique</Button>}
        {data?.books.length > 0 && <Button variant="secondary" disabled={busy} onClick={apply}>Appliquer aux livres existants</Button>}
        <Button type="submit" disabled={busy || !data}>Enregistrer</Button>
      </>}>
      <Segmented label="Niveau de retouche" options={TABS} value={tab} onChange={setTab} />
      {!data ? <StatusText>{status || 'Chargement…'}</StatusText> : <>
        {tab === 'series' && <>
          <p>Repris dans tous les livres de la série, y compris les prochains. Un champ vide garde la valeur automatique.</p>
          <div class="meta__grid">
            {SERIES_FIELDS.map(([key, label, max]) => <Text key={key} id={'meta-s-' + key} label={label} max={max} value={series[key]} placeholder={data.defaults[key] || 'Non renseigné'} onInput={v => editSeries(key, v)} />)}
            <div class="meta__wide"><Field label="Sens de lecture" for="meta-s-Manga">
              <Select id="meta-s-Manga" class="select--full" value={series.Manga} options={DIRECTIONS} onChange={e => editSeries('Manga', e.currentTarget.value)} />
            </Field></div>
            <Text id="meta-s-Summary" label="Résumé" max={5000} wide area value={series.Summary} placeholder="Non renseigné" onInput={v => editSeries('Summary', v)} />
          </div>
        </>}
        {tab === 'book' && (entry ? <>
          {picker}
          <p>Un champ vide garde la valeur automatique ou celle de la série.{entry.pages != null && ` Pages (${entry.pages}) et signets : gérés automatiquement.`}</p>
          <div class="meta__grid">
            {BOOK_FIELDS.map(([key, label, max]) => <Text key={name + key} id={'meta-b-' + key} label={label} max={max} value={book[key]} placeholder={inherited(key)} onInput={v => editBook(key, v)} />)}
            <Text key={name} id="meta-b-Summary" label="Résumé" max={5000} wide area value={book.Summary} placeholder={inherited('Summary')} onInput={v => editBook('Summary', v)} />
          </div>
        </> : noBook)}
        {tab === 'xml' && (entry ? <>{picker}<pre class="meta__xml">{xml}</pre></> : noBook)}
        <StatusText>{status}</StatusText>
      </>}
    </Dialog>
  );
}
