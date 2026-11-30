export async function api(url, opts) {
  let r;
  try { r = await fetch(url, opts); } catch { throw Error('Le serveur local ne répond pas.'); }
  let d = null;
  try { d = await r.json(); } catch { /* réponse non JSON */ }
  if (!r.ok) throw Error((d && d.detail) || `Erreur ${r.status}.`);
  return d;
}
export const post = (url, data) => api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });

export const quiet = p => p.catch(() => { /* la prochaine action réessaiera */ });
