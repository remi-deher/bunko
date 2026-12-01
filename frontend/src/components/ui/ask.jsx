import { signal } from '@preact/signals';
import { useEffect, useState } from 'preact/hooks';
import { Button } from './Button.jsx';
import { Checkbox, Field, Select } from './Field.jsx';
import { Dialog } from './Dialog.jsx';

/* Confirmation générique, appelée comme une fonction : `const r = await ask({ … })` → { ok, value, checked }.
   info : simple message (un seul bouton) ; options : liste de choix [{ value, label }] ; checkLabel : case facultative. */
let requestSig = null;
const getReq = () => requestSig || (requestSig = signal(null));

export function ask(opts) {
  const request = getReq();
  if (request.value) {
    const prev = request.value;
    request.value = null;
    prev.resolve({ ok: false, value: null, checked: false });
  }
  return new Promise(resolve => { request.value = { ...opts, resolve }; });
}

export function AskHost() {
  const request = getReq(), req = request.value;
  const [value, setValue] = useState(''), [checked, setChecked] = useState(false);
  useEffect(() => {
    if (req) {
      setValue(req.options ? (req.selected || req.options[0]?.value || '') : '');
      setChecked(!!req.defaultChecked);
    }
  }, [req]);
  const finish = ok => {
    if (!req) return;
    request.value = null;
    req.resolve({ ok, value: ok && req.options ? value : null, checked: ok ? checked : false });
  };
  return (
    <Dialog open={!!req} size="sm" title={req?.title} onClose={() => finish(false)} as="form"
      onSubmit={e => { e.preventDefault(); finish(true); }}
      footer={<>
        {!req?.info && <Button variant="secondary" onClick={() => finish(false)}>Annuler</Button>}
        <Button type="submit" variant={req?.danger ? 'danger' : 'primary'}>{req?.ok || 'Confirmer'}</Button>
      </>}>
      {req?.text && <p style={{ whiteSpace: 'pre-line' }}>{req.text}</p>}
      {req?.options && (
        <Field label={req.label} for="ask-select">
          <Select id="ask-select" value={value} onChange={e => setValue(e.currentTarget.value)} options={req.options} class="select--full" />
        </Field>
      )}
      {req?.checkLabel && (
        <Checkbox label={req.checkLabel} checked={checked} onChange={e => setChecked(e.currentTarget.checked)} />
      )}
    </Dialog>
  );
}
