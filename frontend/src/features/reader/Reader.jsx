import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import { Button, Select } from '../../components/ui/index.js';
import { ReadKind } from '../../lib/contracts.js';
import { READER_MODE_OPTIONS as MODES } from '../../lib/labels.js';
import { setSetting } from '../../lib/store.js';
import { current } from '../series/store.js';
import { closeReader, neighbour, openNeighbour, pageUrl, reader, saveProgress, setMode, setPage } from './reader.js';
import './reader.css';

const KIND_LABEL = { book: 'Livre téléchargé', images: 'Images enregistrées', preview: 'Aperçu en ligne (non téléchargé)' };
const SCROLL_WINDOW = 8;

function ReaderImage({ req, index, total, className, loading = 'lazy', onRatio }) {
  const [failed, setFailed] = useState(false), [attempt, setAttempt] = useState(0);
  useEffect(() => { setFailed(false); setAttempt(0); }, [req, index]);
  if (failed) {
    return (
      <div data-i={index} class="reader__missing" role="alert">
        <span>Page {index + 1} : image indisponible.</span>
        <Button variant="secondary" size="sm" onClick={() => { setFailed(false); setAttempt(a => a + 1); }}>Réessayer</Button>
      </div>
    );
  }
  return (
    <img key={attempt} data-i={index} src={pageUrl(req, index, attempt)} alt={`Page ${index + 1} sur ${total}`}
      class={className} loading={loading} decoding="async"
      onLoad={e => {
        const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
        if (w > 0 && h > 0 && onRatio) onRatio(index, `${w} / ${h}`);
      }}
      onError={() => setFailed(true)} />
  );
}

function ScrollPages({ r, bodyRef }) {
  const { info, req, page } = r, initialPage = useRef(r.page), ratios = useRef(new Map());
  useLayoutEffect(() => {
    ratios.current = new Map();
    initialPage.current = r.page;
    const body = bodyRef.current;
    if (!body) return;
    if (initialPage.current > 0) {
      body.querySelector(`[data-i="${initialPage.current}"]`)?.scrollIntoView({ block: 'start', behavior: 'instant' });
    } else {
      body.scrollTop = 0;
    }
  }, [req]);
  const rememberRatio = (idx, ratio) => { ratios.current.set(idx, ratio); };
  return Array.from({ length: info.pages }, (_, i) => {
    const dist = Math.abs(i - page);
    if (dist > SCROLL_WINDOW) {
      return <div key={i} data-i={i} class="reader__slot" style={{ aspectRatio: ratios.current.get(i) || '2 / 3' }} />;
    }
    return <ReaderImage key={i} req={req} index={i} total={info.pages} loading={dist <= 2 ? 'eager' : 'lazy'} onRatio={rememberRatio} />;
  });
}

function PagedView({ r }) {
  const { info, req, page } = r;
  useEffect(() => {
    for (const next of [page + 1, page + 2, page - 1]) {
      if (next >= 0 && next < info.pages) new Image().src = pageUrl(req, next);
    }
  }, [page, req, info.pages]);
  return <ReaderImage key={page} req={req} index={page} total={info.pages} className="reader__page" loading="eager" />;
}

/** Lecteur plein écran (fenêtre modale native), clavier et balayage tactile. */
export function Reader() {
  const r = reader.value, dlg = useRef(null), surface = useRef(null), body = useRef(null), touchX = useRef(null), tick = useRef(false);
  useEffect(() => {
    const d = dlg.current;
    if (r && !d.open) d.showModal();
    if (!r && d.open) d.close();
  }, [!!r]);
  useEffect(() => { if (r?.info) body.current?.focus({ preventScroll: true }); }, [r?.info]);

  const cur = current.value, paged = Boolean(r?.info?.pages && r.mode !== 'scroll'), rtl = r?.mode === 'page-rtl';
  const step = d => setPage(r.page + (rtl ? -d : d));
  const [fullscreenError, setFullscreenError] = useState(''), [chrome, setChrome] = useState(true);
  useEffect(() => { setChrome(true); }, [r?.req]);
  async function toggleFull() {
    try {
      if (document.fullscreenElement === surface.current) await document.exitFullscreen();
      else await surface.current.requestFullscreen();
      setFullscreenError('');
    } catch {
      setFullscreenError('Le plein écran est indisponible dans ce navigateur.');
    }
  }
  useEffect(() => { if (!r) setFullscreenError(''); }, [!!r]);

  function onKey(e) {
    if (!r || /^(SELECT|INPUT|TEXTAREA)$/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    if (paged && k === 'ArrowRight') step(1);
    else if (paged && k === 'ArrowLeft') step(-1);
    else if (paged && k === ' ' && e.target.tagName !== 'BUTTON') setPage(r.page + (e.shiftKey ? -1 : 1));
    else if (paged && k === 'Home') setPage(0);
    else if (paged && k === 'End') setPage(r.info.pages - 1);
    else if (k === 'n' || k === 'N') openNeighbour(1);
    else if (k === 'p' || k === 'P') openNeighbour(-1);
    else if (k === 'f' || k === 'F') toggleFull();
    else return;
    e.preventDefault();
  }
  // Défilement : mémorise la page visible.
  function onScroll() {
    if (paged || tick.current || !r) return;
    tick.current = true;
    requestAnimationFrame(() => {
      tick.current = false;
      const b = body.current; if (!b || reader.value?.req !== r.req || reader.value.mode !== 'scroll' || !r.info?.pages) return;
      const top = b.getBoundingClientRect().top; let idx = 0;
      for (const el of b.querySelectorAll('[data-i]')) { idx = Number(el.dataset.i); if (el.getBoundingClientRect().bottom > top + 10) break; }
      if (idx !== reader.value.page) { reader.value = { ...reader.value, page: idx }; saveProgress(); }
    });
  }

  // Mode immersif (tactile ou petit écran) : un toucher au centre masque ou affiche les commandes ; les bords tournent les pages.
  function onTap(e) {
    if (!r?.info?.pages || !matchMedia('(max-width: 800px), (pointer: coarse)').matches || e.target.closest('button, a, select, input, iframe')) return;
    const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width;
    if (paged && x < .3) step(-1);
    else if (paged && x > .7) step(1);
    else setChrome(c => !c);
  }

  const req = r?.req, chap = req?.chapter, prev = r && neighbour(-1), next = r && neighbour(1);
  const bookmarks = r?.info?.bookmarks || [];
  const activeBookmark = bookmarks.find(mark => mark.page === r.page);
  const sourceUrl = r?.info?.source_url || (chap && cur?.urls?.[chap]);
  const title = req ? req.title || (chap ? `${cur?.title} · chapitre ${chap}` : cur?.title) : '';
  const note = !r ? '' : !r.info && !r.error ? (r.req.kind === ReadKind.PREVIEW && r.req.source ? `Chargement de l’aperçu depuis ${r.req.source}… cela peut prendre une minute la première fois.` : 'Chargement…') : r.info?.partial ? 'Images enregistrées : le chapitre peut être incomplet si le téléchargement a été interrompu.'
    : r.info && !r.info.pages && r.info.pdf ? 'Ce livre existe seulement en PDF : lecteur du navigateur.' : '';

  return (
    <dialog ref={dlg} class="reader" aria-labelledby="reader-title" onClose={closeReader} onKeyDown={onKey}>
      {r && <div ref={surface} class={'reader__surface' + (chrome ? '' : ' reader__surface--immersive')}>
        <div class="reader__bar">
          <Button variant="secondary" size="sm" icon="close" onClick={closeReader}>Fermer</Button>
          <div class="reader__titles"><strong id="reader-title">{title}</strong><small>{KIND_LABEL[req.kind]}</small></div>
          <div class="reader__tools">
            {chap && <>
              <Button variant="secondary" size="sm" disabled={!prev} aria-label="Chapitre précédent" onClick={() => openNeighbour(-1)}>‹ Chapitre</Button>
              <Button variant="secondary" size="sm" disabled={!next} aria-label="Chapitre suivant" onClick={() => openNeighbour(1)}>Chapitre ›</Button>
            </>}
            {bookmarks.length > 0 && <>
              <label class="sr-only" for="rd-jump">Aller à</label>
              <Select size="sm" id="rd-jump" class="reader__select" value={activeBookmark ? String(activeBookmark.page) : ''} onChange={e => {
                if (!e.currentTarget.value) return;
                const p = Number(e.currentTarget.value);
                setPage(p);
                if (!paged) requestAnimationFrame(() => body.current?.querySelector(`[data-i="${p}"]`)?.scrollIntoView({ block: 'start', behavior: 'instant' }));
              }} options={[{ value: '', label: 'Aller à…' }, ...bookmarks.map(m => ({ value: String(m.page), label: m.title }))]} />
            </>}
            <label class="sr-only" for="rd-mode">Mode de lecture</label>
            <Select size="sm" id="rd-mode" class="reader__select" value={r.mode} options={MODES} onChange={e => { setSetting('mode', e.currentTarget.value); setMode(e.currentTarget.value); }} />
            <Button variant="secondary" size="sm" iconOnly icon="fullscreen" aria-label="Plein écran (touche F)" onClick={toggleFull} />
            {sourceUrl && <Button variant="secondary" size="sm" href={sourceUrl} target="_blank" rel="noopener noreferrer" icon="external">Voir sur le site</Button>}
          </div>
        </div>
        {fullscreenError && <p class="reader__note" role="status">{fullscreenError}</p>}
        {note && <p class="reader__note" role="status">{note}</p>}
        <div ref={body} class={'reader__body' + (paged ? ' reader__body--paged' : ' reader__body--scroll')} tabIndex={0} onScroll={onScroll} onClick={onTap}
          onTouchStart={e => { touchX.current = e.touches.length === 1 ? e.touches[0].clientX : null; }}
          onTouchEnd={e => { if (touchX.current === null || !paged) return; const dx = e.changedTouches[0].clientX - touchX.current; touchX.current = null; if (Math.abs(dx) > 60) step(dx < 0 ? 1 : -1); }}>
          {r.error && <p class="reader__missing" role="alert">{r.error}</p>}
          {r.info && !r.info.pages && (r.info.pdf ? <iframe class="reader__pdf" src={r.info.pdf} title="Lecteur PDF" /> : <p class="reader__note">Aucune page à afficher.</p>)}
          {r.info?.pages > 0 && (paged ? <PagedView r={r} /> : <ScrollPages r={r} bodyRef={body} />)}
        </div>
        {paged && (
          <div class={'reader__pager' + (rtl ? ' reader__pager--rtl' : '')}>
            <Button variant="secondary" size="sm" disabled={r.page === 0} onClick={() => setPage(r.page - 1)}>{rtl ? 'Page précédente ›' : '‹ Page précédente'}</Button>
            <span role="status">Page {r.page + 1} / {r.info.pages}</span>
            <Button variant="secondary" size="sm" disabled={r.page === r.info.pages - 1} onClick={() => setPage(r.page + 1)}>{rtl ? '‹ Page suivante' : 'Page suivante ›'}</Button>
          </div>
        )}
        <p class="reader__keys"><kbd>←</kbd> <kbd>→</kbd> pages · <kbd>Espace</kbd> suite · <kbd>N</kbd>/<kbd>P</kbd> chapitre · <kbd>F</kbd> plein écran · <kbd>Échap</kbd> fermer</p>
      </div>}
    </dialog>
  );
}
