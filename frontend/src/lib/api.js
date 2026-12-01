export async function api(url, opts) {
  let r;
  try { r = await fetch(url, opts); } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw Error('Le serveur local ne répond pas.');
  }
  let d = null;
  try { d = await r.json(); } catch { /* réponse non JSON */ }
  if (r.status === 401) {
    location.assign('/login.html?next=' + encodeURIComponent(location.pathname + location.search + location.hash));
    throw Error('Connexion requise.');
  }
  if (!r.ok) throw Error((d && d.detail) || `Erreur ${r.status}.`);
  return d;
}
export const post = (url, data, opts) => api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}), ...opts });

export const quiet = p => p.catch(() => { /* la prochaine action réessaiera */ });
export const put = (url, data) => api(url, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });
export const del = url => api(url, { method: 'DELETE' });
