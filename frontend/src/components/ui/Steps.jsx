import './Steps.css';

/** Indicateur d’étapes d’un assistant. steps : libellés ; current : index de l’étape affichée. */
export function Steps({ steps, current }) {
  return (
    <ol class="steps" aria-label="Étapes">
      {steps.map((label, i) => (
        <li key={label} class={'steps__item' + (i < current ? ' steps__item--done' : '') + (i === current ? ' steps__item--current' : '')}
          aria-current={i === current ? 'step' : undefined}>
          <span class="steps__dot" aria-hidden="true">{i < current ? '✓' : i + 1}</span>
          <span class="steps__label">{label}</span>
        </li>
      ))}
    </ol>
  );
}
