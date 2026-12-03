// Client de l'API : un seul endroit pour les en-têtes, le corps JSON, les messages d'erreur et la redirection vers la
// connexion. Testé par tests/js/login.test.mjs et tests/js/api.test.mjs.
const JSON_HEADERS = { 'Content-Type': 'application/json' };

// Page de connexion qui ramènera ici (chemin, requête et ancre conservés).
export const loginUrl = () => '/login.html?next=' + encodeURIComponent(location.pathname + location.search + location.hash);

// Adresse avec ses paramètres ; une valeur undefined ou null est omise.
export function withQuery(path, params) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params || {})) if (value !== undefined && value !== null) query.append(key, String(value));
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

// Requête sans redirection : { ok, status, data, detail }. Pour les pages de connexion et l'assistant, qui traitent
// eux-mêmes chaque statut. `body` est envoyé en JSON ; une requête annulée (AbortError) est relancée telle quelle.
export async function request(url, { method = 'GET', body, signal, keepalive, priority } = {}) {
  let response;
  try {
    response = await fetch(url, { method, signal, keepalive, ...(priority ? { priority } : {}), ...(body === undefined ? {} : { headers: JSON_HEADERS, body: JSON.stringify(body) }) });
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw Error('Le serveur local ne répond pas.');
  }
  let data = null;
  try { data = await response.json(); } catch { /* réponse non JSON */ }
  const detail = (data && typeof data.detail === 'string' && data.detail) || `Erreur ${response.status}.`;
  return { ok: response.ok, status: response.status, data, detail };
}

// Requête de l'application : renvoie les données ; 401 mène à la connexion ; une erreur lève Error(message du serveur).
export async function api(url, { method, body, signal, priority } = {}) {
  const r = await request(url, { method, body, signal, priority });
  if (r.status === 401) {
    location.assign(loginUrl());
    throw Error('Connexion requise.');
  }
  if (!r.ok) throw Error(r.detail);
  return r.data;
}
export const post = (url, data = {}, opts) => api(url, { ...opts, method: 'POST', body: data });
export const put = (url, data = {}, opts) => api(url, { ...opts, method: 'PUT', body: data });
export const patch = (url, data = {}, opts) => api(url, { ...opts, method: 'PATCH', body: data });
export const del = (url, opts) => api(url, { ...opts, method: 'DELETE' });

// Envoi sans attendre de réponse ni signaler d'échec (la prochaine action réessaiera).
export const quiet = p => p.catch(() => { /* la prochaine action réessaiera */ });
// Envoi qui survit à la fermeture de la page (progression, nouveautés vues, préréglages).
export const sendOnLeave = (url, body) => quiet(request(url, { method: 'POST', body, keepalive: true }));

// État de la session ({ auth, authenticated, setup_required, … }) ou null si le serveur ne répond pas.
export const getSession = () => request('/api/auth/session').then(r => (r.ok ? r.data : null)).catch(() => null);

// Requête « la plus récente seulement » : `next()` annule la précédente et renvoie le signal de la nouvelle ;
// `isCurrent(signal)` dit si une réponse arrivée est encore attendue ; `cancel()` annule tout.
export function latestRequest() {
  let ctrl = null;
  return {
    next() { ctrl?.abort(); ctrl = new AbortController(); return ctrl.signal; },
    isCurrent: signal => ctrl !== null && ctrl.signal === signal,
    cancel() { ctrl?.abort(); ctrl = null; },
  };
}
