import { useEffect, useRef, useState } from 'preact/hooks';
import { Button, Checkbox, Dialog, Input, Select, StatusStrip, StatusText } from '../../components/ui/index.js';
import { api, post, put } from '../../lib/api.js';
import { useBus } from '../../lib/useBus.js';
import { EventType, LIMITS } from '../../lib/contracts.js';
import { withinLimits } from '../../lib/labels.js';
import { followSummary, newChaptersText, quietValue, splitQuiet } from '../../lib/logic.js';
import { plural } from '../../lib/util.js';
import './FollowPanel.css';

const nowSec = () => Date.now() / 1000;
const MAX = LIMITS.followMaxChapters;
const INTERVALS = [[1, 'Toutes les heures'], [3, 'Toutes les 3 heures'], [6, 'Toutes les 6 heures'], [12, 'Toutes les 12 heures'], [24, 'Tous les jours'], [48, 'Tous les 2 jours'], [168, 'Toutes les semaines']];
const HOURS = Array.from({ length: 24 }, (_, h) => ({ value: String(h), label: `${h} h` }));

/** Réglages du suivi automatique (vérification périodique des séries suivies). */
export function FollowPanel() {
  const [st, setSt] = useState(null), [error, setError] = useState(''), [msg, setMsg] = useState(''), [max, setMax] = useState('');
  const [open, setOpen] = useState(false);
  const token = useRef(0), maxFocused = useRef(false);

  async function load() {
    const t = ++token.current;
    try {
      const d = await api('/api/follow');
      if (t !== token.current) return;
      setSt(d); setError('');
      if (!maxFocused.current) setMax(String(d.settings.max_chapters));
    } catch (err) { setError('Indisponible : ' + err.message); }
  }
  useEffect(() => {
    load();
  }, []);
  useBus({
    [EventType.FOLLOW_NOTE]: d => { setMsg(`${d.title} : ${d.message}`); load(); },
    [EventType.SERIES_NEW_CHAPTERS]: d => setMsg(newChaptersText(d)),
  });

  async function save(patch) {
    try { await put('/api/follow/settings', patch); setMsg(''); }
    catch (err) { setMsg('Réglage refusé : ' + err.message); }
    load();
  }
  async function runNow() {
    try {
      const d = await post('/api/follow/run');
      setMsg(`Vérification lancée : ${plural(d.series.length, 'série', 'séries')}, une à la fois (les nouveaux chapitres apparaîtront ici).`);
    } catch (err) { setMsg('Impossible de lancer la vérification : ' + err.message); }
    load();
  }

  const s = st?.settings, q = s ? splitQuiet(s.quiet) : null;
  const intervals = s && !INTERVALS.some(([h]) => h === s.interval_hours) ? [...INTERVALS, [s.interval_hours, `Toutes les ${s.interval_hours} h`]] : INTERVALS;
  const alerts = st ? st.series.filter(x => x.alert) : [];
  const saveQuiet = (from, to) => {
    if (from !== '' && to === '') to = String((Number(from) + 8) % 24);
    save({ quiet: quietValue(from, to) });
  };
  return (
    <>
      <StatusStrip tone={alerts.length ? 'warning' : 'ok'} actions={<>
        <Button variant="ghost" size="sm" disabled={!s || !s.enabled || !st.series.length} onClick={runNow}>Vérifier maintenant</Button>
        <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>Réglages</Button>
      </>}>
        <b>Suivi automatique</b> · {error || (st ? followSummary(st, nowSec()) : 'Chargement…')}
      </StatusStrip>
      <StatusText>{!open && msg}</StatusText>
      <Dialog open={open} onClose={() => setOpen(false)} size="lg" title="Suivi automatique" footer={<Button variant="secondary" onClick={() => setOpen(false)}>Fermer</Button>}>
      {s && (
        <div class="follow__body">
          <Checkbox label="Vérifier automatiquement les séries suivies" checked={s.enabled} onChange={e => save({ enabled: e.currentTarget.checked })} />
          <div class="follow__row">
            <label for="follow-interval">Fréquence</label>
            <Select size="sm" id="follow-interval" value={String(s.interval_hours)} onChange={e => save({ interval_hours: Number(e.currentTarget.value) })}
              options={intervals.map(([h, l]) => ({ value: String(h), label: l }))} />
            <label for="follow-quiet-from">Pause la nuit, de</label>
            <Select size="sm" id="follow-quiet-from" value={q ? String(q[0]) : ''} onChange={e => saveQuiet(e.currentTarget.value, q ? String(q[1]) : '')}
              options={[{ value: '', label: 'Jamais' }, ...HOURS]} />
            <label for="follow-quiet-to">à</label>
            <Select size="sm" id="follow-quiet-to" value={q ? String(q[1]) : ''} disabled={!q} onChange={e => saveQuiet(q ? String(q[0]) : '', e.currentTarget.value)}
              options={q ? HOURS : [{ value: '', label: '—' }, ...HOURS]} />
          </div>
          <div class="follow__row">
            <label for="follow-max">Téléchargement automatique : au plus</label>
            <Input size="sm" id="follow-max" type="number" min={MAX.min} max={MAX.max} inputMode="numeric" aria-describedby="follow-max-help" value={max}
              onInput={e => setMax(e.currentTarget.value)} onFocus={() => { maxFocused.current = true; }} onBlur={() => { maxFocused.current = false; }}
              onChange={e => {
                const v = Number(e.currentTarget.value);
                if (!withinLimits(v, MAX)) { setMsg(`La limite doit être un nombre entier entre ${MAX.min} et ${MAX.max}.`); setMax(String(s.max_chapters)); return; }
                save({ max_chapters: v });
              }} />
            <span>chapitres</span>
          </div>
          <p id="follow-max-help" class="follow__hint">Au-delà de cette limite par actualisation, rien n’est téléchargé tout seul : choisissez les chapitres vous-même.</p>
          {alerts.length > 0 && (
            <ul class="follow__alerts" aria-label="Séries dont la vérification échoue">
              {alerts.map(x => <li key={x.url || x.title}><b>{x.title}</b><span>{x.alert}</span></li>)}
            </ul>
          )}
          <p class="follow__hint">Suivez une série depuis sa fiche (bouton « Suivre »). Une série est vérifiée à la fois, avec une pause entre deux.</p>
          <StatusText>{msg}</StatusText>
        </div>
      )}

      </Dialog>
    </>
  );
}
