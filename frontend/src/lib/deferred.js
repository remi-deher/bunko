// File d'envoi différé (fonction pure, testée par tests/js/deferred.test.mjs) : les valeurs ajoutées — par clé, la
// dernière l'emporte — partent ensemble `delay` ms après la première, ou tout de suite avec `flush()` (fermeture de la
// page, changement de chapitre).
export function deferredQueue(delay, send) {
  let items = {}, timer = null;
  function flush() {
    clearTimeout(timer); timer = null;
    if (!Object.keys(items).length) return;
    const batch = items; items = {};
    send(batch);
  }
  return {
    add(key, value) { items[key] = value; if (!timer) timer = setTimeout(flush, delay); },
    peek: key => items[key],
    flush,
  };
}
