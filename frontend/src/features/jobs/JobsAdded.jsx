import { jobsAddedText } from '../../lib/logic.js';

/** Confirmation d'ajout de tâches, avec le lien vers la page des téléchargements. */
export function JobsAdded({ ids, skipped = 0 }) {
  return <>{jobsAddedText(ids, skipped)} <a href="#/telechargements">Suivre dans Téléchargements</a></>;
}
