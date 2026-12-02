import { useEffect, useState } from 'preact/hooks';
import { Button, Checkbox, Fieldset, Input, OptionList, Panel, Segmented, StatusText } from '../../components/ui/index.js';
import { post } from '../../lib/api.js';
import { ChapterState, Grouping, JOB_DEFAULTS, LIMITS } from '../../lib/contracts.js';
import { FORMAT_OPTIONS, FORMAT_TEXT, GROUPING_OPTIONS, LECTURE_OPTIONS, isToCheck, validBatchSize as validSize } from '../../lib/labels.js';
import { describe, planText, unitNoun } from '../../lib/logic.js';
import { S, prefsFor, savePrefs } from '../../lib/store.js';
import { JobsAdded } from '../jobs/JobsAdded.jsx';
import { plural } from '../../lib/util.js';
import { current, notifyJobsChanged, refetch, reloadCurrent, selected, stateOf } from './store.js';
import { useGroupPlan } from './useGroupPlan.js';

const DEFAULTS = JOB_DEFAULTS, BATCH = LIMITS.batchSize;

// Réglages par série, avec repli sur le dernier choix.
function initialPrefs(url) {
  const p = prefsFor(url);
  return {
    form: p ? { lecture: p.lecture || DEFAULTS.lecture, format: p.format || DEFAULTS.format, grouping: p.grouping || DEFAULTS.grouping, size: validSize(p.size) ? String(p.size) : String(DEFAULTS.size) } : { ...DEFAULTS, size: String(DEFAULTS.size) },
    note: p ? (S.prefs[url] ? 'Réglages repris de votre dernier téléchargement de cette série.' : 'Réglages repris de votre dernier choix.') : '',
  };
}

/** Résumé de ce qui sera créé (texte, répartition par source, avertissements). */
function summarize(cur, form, list, gp) {
  const noun = unitNoun(list), n = list.length, m = gp ? Object.values(gp.plan).reduce((t, l) => t + l.length, 0) : n, size = Math.floor(Number(form.size));
  if (!n) return { m, text: 'Sélectionnez au moins un chapitre ou un volume pour voir le résumé.', warn: '' };
  const k = gp ? Object.keys(gp.plan).length : 1;
  let group;
  if (!m) group = 'aucun fichier';
  else if (form.grouping === Grouping.CHAPTER) group = plural(m, 'fichier', 'fichiers') + ` (un par ${noun[0]})`;
  else if (form.grouping === Grouping.ALL) group = k > 1 ? `${k} livres (un par source)` : '1 livre';
  else if (!validSize(size)) return { m, text: `Indiquez un nombre de chapitres par livre entre ${BATCH.min} et ${BATCH.max}.`, warn: 'Le regroupement par livres n’est pas valide.' };
  else if (gp) { const books = Object.values(gp.plan).reduce((t, l) => t + Math.ceil(l.length / size), 0); group = books === 1 ? '1 livre' : `${books} livres de ${size} chapitres au plus (par source)`; }
  else { const books = Math.ceil(n / size), rest = n % size; group = size >= n ? '1 livre' : `${books} livres de ${size} chapitres` + (rest ? ` (le dernier : ${plural(rest, 'chapitre', 'chapitres')})` : ''); }
  const fmt = FORMAT_TEXT[form.format];
  const done = list.filter(c => stateOf(c).state === ChapterState.DOWNLOADED).length;
  const check = list.filter(c => isToCheck(stateOf(c).state)).length;
  const bits = [];
  if (done && !cur.group) bits.push(`${plural(done, `${noun[0]} sélectionné est déjà téléchargé`, `${noun[1]} sélectionnés sont déjà téléchargés`)} : les fichiers existants seront conservés, pas recréés.`);
  if (check) bits.push(`${plural(check, `${noun[0]} est`, `${noun[1]} sont`)} à vérifier (erreur, interruption ou état incertain).`);
  return { m, text: `${cur.title} · ${describe(cur.chapters, list)} · ${form.lecture} · ${fmt} · ${group}`, warn: bits.join(' ') };
}

/** Réglages et lancement du téléchargement des chapitres sélectionnés. */
export function DownloadPanel() {
  const cur = current.value, list = [...selected.value];
  const [form, setForm] = useState(() => initialPrefs(cur.url).form), [note, setNote] = useState(() => initialPrefs(cur.url).note);
  const [open, setOpen] = useState(false), [redo, setRedo] = useState(false), [busy, setBusy] = useState(false), [status, setStatus] = useState(null);
  useEffect(() => { const p = initialPrefs(cur.url); setForm(p.form); setNote(p.note); setRedo(false); setStatus(null); }, [cur.url]);

  const update = (key, value) => {
    const next = { ...form, [key]: value }; setForm(next);
    const size = Math.floor(Number(next.size));
    savePrefs(cur.url, { lecture: next.lecture, format: next.format, grouping: next.grouping, size: validSize(size) ? size : DEFAULTS.size });
    setNote('Réglages mémorisés pour la prochaine fois.');
  };
  // Fiche unifiée : répartition entre les sources, calculée par le serveur (null pendant le calcul).
  const downloaded = list.filter(c => stateOf(c).state === ChapterState.DOWNLOADED);
  const redoList = cur.group && redo ? downloaded : [];
  const answer = useGroupPlan(cur, list, redoList), gp = answer && !answer.error ? answer : null;
  const sum = summarize(cur, form, list, gp);
  const redoVisible = cur.group && downloaded.length > 0;

  async function choosePreferred(url) {
    if (!cur.group || url === cur.preferred) return;
    try {
      await post(`/api/groups/${cur.id}/preferred`, { url });
      await refetch(cur);
    } catch (err) { setStatus(err.message); }
  }

  // Fiche unifiée : chapitres encore absents de toutes les sources, pris sur la source préférée avec repli sur l'autre.
  const missing = cur.group ? cur.chapters.filter(c => stateOf(c).state === ChapterState.NONE) : [];
  const missingAnswer = useGroupPlan(cur, missing), missingPlan = missingAnswer && !missingAnswer.error ? missingAnswer : null;

  const submit = e => { e.preventDefault(); return launch(list); };
  async function launch(list) {
    if (!list.length) { setStatus('Sélectionnez au moins un chapitre ou un volume.'); return; }
    const size = Math.floor(Number(form.size));
    if (form.grouping === Grouping.BATCHES && !validSize(size)) { setStatus('Nombre de chapitres par livre invalide.'); return; }
    setBusy(true); setStatus('Envoi…');
    try {
      const base = { chapters: list, format: form.format, lecture: form.lecture, grouping: form.grouping, size: form.grouping === Grouping.BATCHES ? size : null };
      const body = cur.group
        ? { ...base, group: cur.id, prefer: cur.preferred, redo: redoList }
        : { ...base, url: cur.url };
      const r = await post('/api/jobs', body);
      setStatus(<JobsAdded ids={r.ids || [r.id]} skipped={r.skipped?.length || 0} />);
      notifyJobsChanged(); reloadCurrent();
    } catch (err) { setStatus(err.message); } finally { setBusy(false); }
  }

  const members = cur.group ? [...cur.members].sort((x, y) => x.source.localeCompare(y.source)) : [];
  return (
    <Panel as="form" class="dl" aria-labelledby="h-dl" onSubmit={submit}>
      <h2 id="h-dl">Télécharger</h2>
      <p class="dl__count" role="status">{list.length ? `${plural(list.length, `${unitNoun(list)[0]} sélectionné`, `${unitNoun(list)[1]} sélectionnés`)} : ${describe(cur.chapters, list)}.` : 'Aucun élément sélectionné. Cochez des chapitres ou des volumes dans la liste.'}</p>
      {cur.group && (
        <Fieldset legend="Source préférée" hint="Un chapitre absent de cette source est pris sur l’autre.">
          <Segmented name="preferred" value={cur.preferred} onChange={choosePreferred}
            options={members.map(m => ({ value: m.url, label: m.source, title: plural(m.chapters, 'chapitre', 'chapitres') }))} />
        </Fieldset>
      )}
      {missing.length > 0 && (
        <div class="dl__missing">
          <Button variant="secondary" block disabled={busy} onClick={() => launch(missing)}>
            Télécharger les {plural(missing.length, 'chapitre manquant', 'chapitres manquants')}
          </Button>
          <small class="dl__hint">{missingPlan ? `${planText(missingPlan)}. ` : ''}Réglages ci-dessous.</small>
        </div>
      )}
      <div class="dl__prefs">
        <div class="dl__prefs-line">
          <b>{FORMAT_TEXT[form.format]} · {LECTURE_OPTIONS.find(o => o.value === form.lecture)?.title || form.lecture}</b>
          <button type="button" class="dl__link" aria-expanded={String(open)} onClick={() => setOpen(o => !o)}>{open ? 'Fermer' : 'Modifier'}</button>
        </div>
        <small>{GROUPING_OPTIONS.find(o => o.value === form.grouping)?.label}{form.grouping === Grouping.BATCHES ? ` · ${form.size} chapitres par livre` : ''}</small>
      </div>
      {open && <div class="dl__settings">
      <Fieldset legend="Sens de lecture" hint="Webtoon : défilement vertical · Manga : pages, de droite à gauche">
        <Segmented name="lecture" value={form.lecture} onChange={v => update('lecture', v)} options={LECTURE_OPTIONS} />
      </Fieldset>
      <Fieldset legend="Format de fichier">
        <Segmented name="format" value={form.format} onChange={v => update('format', v)} options={FORMAT_OPTIONS} />
      </Fieldset>
      <Fieldset legend="Regroupement" hint="Ces livres sont des regroupements personnels, pas des tomes officiels.">
        <OptionList name="grouping" value={form.grouping} onChange={v => update('grouping', v)} options={GROUPING_OPTIONS} />
        {form.grouping === Grouping.BATCHES && (
          <div class="dl__lots">
            <label for="size">Chapitres par livre</label>
            <Input size="sm" id="size" type="number" min={BATCH.min} max={BATCH.max} inputMode="numeric" value={form.size} onInput={e => update('size', e.currentTarget.value)} />
          </div>
        )}
      </Fieldset>
      </div>}
      {redoVisible && <Checkbox label="Refaire les chapitres déjà téléchargés depuis l’autre source" checked={redo} onChange={e => setRedo(e.currentTarget.checked)} />}
      <div class="dl__summary" aria-live="polite">
        <strong>Résumé</strong>
        <p>{sum.text}</p>
        {cur.group && list.length > 0 && (answer?.error
          ? <p class="dl__warn">Répartition indisponible : {answer.error}</p>
          : <p class="dl__plan">{gp ? planText(gp) : 'Calcul de la répartition entre les sources…'}</p>)}
        {sum.warn && <p class="dl__warn">{sum.warn}</p>}
      </div>
      <div class="dl__launch">
        <StatusText>{status}</StatusText>
        <Button type="submit" size="lg" block disabled={busy}>
          {!list.length ? 'Lancer le téléchargement' : sum.m ? `Lancer le téléchargement (${plural(sum.m, unitNoun(list)[0], unitNoun(list)[1])})` : 'Rien à télécharger'}
        </Button>
      </div>
      <p class="dl__hint">Aucun fichier existant n’est supprimé ni remplacé : un livre déjà présent est conservé.</p>
      {note && <p class="dl__hint">{note}</p>}
    </Panel>
  );
}
