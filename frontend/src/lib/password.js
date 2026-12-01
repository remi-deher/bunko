// Vérification d'un nouveau mot de passe côté interface (le serveur refait la même vérification, et fait foi).
// Fonctions pures, testées par tests/js/password.test.mjs.
import { LIMITS } from './contracts.js';

export const MIN_LENGTH = LIMITS.passwordLength.min;
export const MAX_LENGTH = LIMITS.passwordLength.max;

// Premier problème à signaler, ou '' si le mot de passe et sa confirmation conviennent.
export function passwordProblem(password, confirm, min = MIN_LENGTH) {
  if (!password) return 'Saisissez un mot de passe.';
  if (password.length < min) return `Au moins ${min} caractères (encore ${min - password.length}).`;
  if (password.length > MAX_LENGTH) return `Au plus ${MAX_LENGTH} caractères.`;
  if (!password.trim()) return 'Le mot de passe ne peut pas être fait que d’espaces.';
  if (confirm !== undefined && confirm !== password) return MISMATCH;
  return '';
}
export const MISMATCH = 'Les deux saisies ne correspondent pas.';

// Indication de robustesse : 0 (trop court) à 3 (solide), d'après la longueur et la variété des caractères.
export function passwordStrength(password, min = MIN_LENGTH) {
  if (!password || password.length < min) return 0;
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter(re => re.test(password)).length;
  if (password.length >= 16 || (password.length >= 12 && kinds >= 3)) return 3;
  if (password.length >= 12 || kinds >= 3) return 2;
  return 1;
}
export const STRENGTH_LABEL = ['Trop court', 'Acceptable', 'Bon', 'Solide'];
