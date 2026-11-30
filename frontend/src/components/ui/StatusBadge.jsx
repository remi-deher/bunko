import './StatusBadge.css';

const SYMBOL = { done: '✓', run: '●', wait: '○', warn: '▲', err: '✕', new: '' };

// Pastille d’état (chapitre, tâche). tone : done | run | wait | warn | err | new
export function StatusBadge({ tone, title, children }) {
  return (
    <span class={`badge badge--${tone}`} title={title}>
      {SYMBOL[tone] && <span aria-hidden="true">{SYMBOL[tone]}</span>}{children}
    </span>
  );
}
