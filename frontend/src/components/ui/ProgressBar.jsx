import './ProgressBar.css';

/**
 * Barre de progression accessible. value / max ; value null → progression inconnue (animée).
 * size : sm | md | lg ; tone : accent | brand (sur fond sombre).
 */
export function ProgressBar({ value, max = 100, label, size = 'sm', tone = 'accent', minVisible = 0 }) {
  const unknown = value === null || value === undefined;
  const pct = unknown ? 100 : max ? Math.max(minVisible, Math.min(100, Math.round(value / max * 100))) : 0;
  return (
    <div class={`progress progress--${size} progress--${tone}` + (unknown ? ' progress--unknown' : '')} role="progressbar"
      aria-label={label} aria-valuemin="0" aria-valuemax={max} aria-valuenow={unknown ? undefined : value}>
      <i class="progress__fill" style={{ width: pct + '%' }} />
    </div>
  );
}
