import './Brand.css';

/** Logo et nom de l’application. tone : dark (barre latérale) | light (page de connexion) ; compact : logo seul. */
export function Brand({ tone = 'dark', compact = false }) {
  return (
    <div class={`brand brand--${tone}` + (compact ? ' brand--compact' : '')}>
      <span class="brand__mark" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 7h12M6 11h12M6 15h12M6 19h8" /></svg>
      </span>
      <span class="brand__name">bunko<small class="brand__tagline">Votre bibliothèque</small></span>
    </div>
  );
}
