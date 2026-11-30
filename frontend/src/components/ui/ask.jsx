import { signal } from '@preact/signals';
import { useEffect, useState } from 'preact/hooks';
import { Button } from './Button.jsx';
import { Dialog } from './Dialog.jsx';
import { Field, Select } from './Field.jsx';

/* Confirmation générique, appelée comme une fonction : `const r = await ask({ … })` → { ok, value }.
   info : simple message (un seul bouton) ; options : liste de choix [{ value, label }]. */
const request = signal(null);

export function ask(opts) {
  return new Promise(resolve => { request.value = { ...opts, resolve }; });
}

export function AskHost() {
  const req = request.value;
  const [value, setValue] = useState('');
  useEffect(() => { if (req && req.options) setValue(req.selected || req.options[0]?.value || ''); }, [req]);
  const finish = ok => {
    if (!req) return;
    request.value = null;
    req.resolve({ ok, value: ok && req.options ? value : null });
  };
  return (
    <Dialog open={!!req} size="sm" title={req?.title} onClose={() => finish(false)} as="form"
      onSubmit={e => { e.preventDefault(); finish(true); }}
      footer={<>
        {!req?.info && <Button variant="secondary" onClick={() => finish(false)}>Annuler</Button>}
        <Button type="submit">{req?.ok || 'Confirmer'}</Button>
      </>}>
      {req?.text && <p>{req.text}</p>}
      {req?.options && (
        <Field label={req.label} for="ask-select">
          <Select id="ask-select" value={value} onChange={e => setValue(e.currentTarget.value)} options={req.options} class="select--full" />
        </Field>
      )}
    </Dialog>
  );
}
