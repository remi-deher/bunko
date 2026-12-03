import { useState } from 'preact/hooks';
import { Button, Checkbox, Icon, StatusText } from '../../components/ui/index.js';
import { READER_DIRECTION_OPTIONS, READER_FIT_OPTIONS, READER_LAYOUT_OPTIONS } from '../../lib/labels.js';
import { revision, setSetting, setting } from '../../lib/store.js';
import { saveForAll, saveForSeries, setOption } from './reader.js';
import './ReaderSettings.css';

// Choix en icônes : le nom du choix actif est écrit sur grand écran, les autres au survol.
function Choice({ label, name, value, options }) {
  return (
    <div class="rset__group">
      <span class="rset__label">{label}</span>
      <div class="rset__seg" role="group" aria-label={label}>
        {options.map(o => (
          <button key={o.value} type="button" class="rset__choice" aria-pressed={String(value === o.value)} aria-label={o.label} title={o.label}
            onClick={() => { setOption(name, o.value); }}>
            <Icon name={o.icon} size={20} />{value === o.value && <span aria-hidden="true">{o.label}</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Tiroir d’affichage, posé au-dessus des planches sans les déplacer. */
export function ReaderSettings({ view }) {
  revision.value;
  const [status, setStatus] = useState('');
  const save = (action, message) => () => { action(); setStatus(message); };
  return (
    <section class="rset" aria-label="Affichage" onChange={() => setStatus('')} onClick={e => { if (e.target.closest('.rset__choice')) setStatus(''); }}>
      <div class="rset__groups">
        <Choice label="Affichage" name="layout" value={view.layout} options={READER_LAYOUT_OPTIONS} />
        {view.layout !== 'vertical' && <Choice label="Sens" name="direction" value={view.direction} options={READER_DIRECTION_OPTIONS} />}
        <Choice label="Ajuster" name="fit" value={view.fit} options={READER_FIT_OPTIONS} />
      </div>
      <div class="rset__foot">
        <Checkbox label="Masquer les barres automatiquement" checked={setting('autohide', 'off') === 'on'}
          onChange={e => setSetting('autohide', e.currentTarget.checked ? 'on' : 'off')} />
        {(view.layout === 'double' || view.layout === 'auto') &&
          <Checkbox label="Couverture seule" checked={view.cover} onChange={e => setOption('cover', e.currentTarget.checked ? 'on' : 'off')} />}
        <span class="rset__default">Par défaut :</span>
        <Button variant="secondary" size="sm" onClick={save(saveForSeries, 'Enregistré pour cette série.')}>Cette série</Button>
        <Button variant="secondary" size="sm" onClick={save(saveForAll, 'Enregistré pour toutes les séries.')}>Toutes</Button>
        <StatusText>{status}</StatusText>
      </div>
    </section>
  );
}
