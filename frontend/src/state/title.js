import { effect } from '@preact/signals';
import { activeJobs, attention, pageTitle } from './app.js';

/* ---------- Titre de l’onglet : tâches actives et fin de tâche pendant l’absence ---------- */
export function syncDocumentTitle() {
  effect(() => {
    document.title = (attention.value ? '✓ ' : '') + (activeJobs.value ? `(${activeJobs.value}) ` : '') + pageTitle.value;
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) attention.value = false; });
}
