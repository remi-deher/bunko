// Adresse de retour après connexion : seulement une page de ce site (fonction pure, testée par tests/js/login.test.mjs).
// L'adresse est analysée comme le ferait le navigateur (tabulations, barres obliques inverses, encodages compris),
// puis rattachée à l'origine du site : aucune redirection vers un autre domaine n'est possible.
export function destination(next, origin) {
  let url;
  try { url = new URL(next || '/', origin); } catch { return origin + '/'; }
  return url.origin === origin ? origin + url.pathname + url.search + url.hash : origin + '/';
}
