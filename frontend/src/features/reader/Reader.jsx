import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import { Button, Icon, Menu } from '../../components/ui/index.js';
import { ReadKind } from '../../lib/contracts.js';
import { READER_MODE_OPTIONS as MODES } from '../../lib/labels.js';
import { isDoubleMode, isRtlMode, spreadPages, spreadStep } from '../../lib/logic.js';
import { setSetting } from '../../lib/store.js';
import { current } from '../series/store.js';
import { closeReader, neighbour, openNeighbour, pageUrl, reader, saveProgress, setCover, setMode, setPage } from './reader.js';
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

/** Page par page : une page, ou deux côte à côte (double page, la première à droite en lecture de droite à gauche). */
function PagedView({ r }) {
  const { info, req, page, mode, cover } = r, double = isDoubleMode(mode);
  const shown = double ? spreadPages(page, info.pages, cover) : [page];
  const order = isRtlMode(mode) ? [...shown].reverse() : shown;
  useEffect(() => {
    const ahead = double ? [spreadStep(page, 1, info.pages, cover), spreadStep(page, 1, info.pages, cover) + 1, spreadStep(page, -1, info.pages, cover)] : [page + 1, page + 2, page - 1];
    for (const next of ahead) if (next >= 0 && next < info.pages && !shown.includes(next)) new Image().src = pageUrl(req, next);
  }, [page, req, info.pages, mode, cover]);
  return (
    <div class={'reader__spread' + (order.length > 1 ? ' reader__spread--double' : '')}>
      {order.map(i => <ReaderImage key={i} req={req} index={i} total={info.pages} className="reader__page" loading="eager" />)}
    </div>
  );
}

/** Lecteur plein écran (fenêtre modale native), clavier et balayage tactile. */
export function Reader() {
  const r = reader.value, dlg = useRef(null), surface = useRef(null), body = useRef(null), touchX = useRef(null), tick = useRef(false);
  useEffect(() => {
    const d = dlg.current;
    if (r && !d.open) d.showModal();
    if (!r && d.open) d.close();
  }, [!!r]);
  useEffect(() => { if (r?.info) body.current?.focus({ preventScroll: true }); }, [r?.req, !!r?.info]);

  const cur = current.value, paged = Boolean(r?.info?.pages && r.mode !== 'scroll'), rtl = isRtlMode(r?.mode), double = isDoubleMode(r?.mode);
  // d : +1 page suivante, -1 précédente, dans le sens de lecture (la double page avance de deux).
  const turn = d => setPage(double ? spreadStep(r.page, d, r.info.pages, r.cover) : r.page + d);
  const step = d => turn(rtl ? -d : d);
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
    else if (paged && k === ' ' && e.target.tagName !== 'BUTTON') turn(e.shiftKey ? -1 : 1);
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

  // Un toucher ou un clic au centre masque ou affiche les commandes ; en page par page, les bords tournent les pages.
  function onTap(e) {
    if (!r?.info?.pages || e.target.closest('button, a, select, input, iframe')) return;
    const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width;
    if (paged && x < .3) step(-1);
    else if (paged && x > .7) step(1);
    else setChrome(c => !c);
  }
  const jump = p => {
    setPage(p);
    if (!paged) requestAnimationFrame(() => body.current?.querySelector(`[data-i="${p}"]`)?.scrollIntoView({ block: 'start', behavior: 'instant' }));
  };

  const req = r?.req, chap = req?.chapter, prev = r && neighbour(-1), next = r && neighbour(1);
  const bookmarks = r?.info?.bookmarks || [];
  const sourceUrl = r?.info?.source_url || (chap && cur?.urls?.[chap]);
  const title = req ? req.title || (chap ? `${cur?.title} · chapitre ${chap}` : cur?.title) : '';
  const total = r?.info?.pages || 0;
  const shown = r && total ? (double && paged ? spreadPages(r.page, total, r.cover) : [r.page]) : [];
  const where = shown.length > 1 ? `${shown[0] + 1}–${shown[1] + 1}` : String(shown[0] + 1);
  const note = !r ? '' : r.info?.capture_error ? `Collecte interrompue : ${r.info.capture_error}` : r.info?.collecting ? 'Collecte des planches en cours…' : !r.info && !r.error ? (r.req.kind === ReadKind.PREVIEW && r.req.source ? `Chargement de l’aperçu depuis ${r.req.source}… cela peut prendre une minute la première fois.` : 'Chargement…') :
    r.info && !r.info.pages && r.info.pdf ? 'Ce livre existe seulement en PDF : lecteur du navigateur.' : '';
  const menu = !r ? [] : [
    { heading: 'Mode de lecture' },
    ...MODES.map(m => ({ label: m.label, checked: r.mode === m.value, onSelect: () => { setSetting('mode', m.value); setMode(m.value); } })),
    ...(double ? [{ label: 'Couverture', checked: r.cover, toggle: true, onSelect: () => setCover(!r.cover) }] : []),
    ...(chap ? [{ separator: true }, { label: '‹ Chapitre précédent', onSelect: () => openNeighbour(-1), disabled: !prev }, { label: 'Chapitre suivant ›', onSelect: () => openNeighbour(1), disabled: !next }].filter(i => !i.disabled) : []),
    ...(bookmarks.length ? [{ separator: true }, { heading: 'Aller à' }, ...bookmarks.map(m => ({ label: m.title, onSelect: () => jump(m.page) }))] : []),
    { separator: true },
    { label: 'Plein écran', icon: 'fullscreen', onSelect: toggleFull },
    ...(sourceUrl ? [{ label: 'Voir sur le site', icon: 'external', onSelect: () => window.open(sourceUrl, '_blank', 'noopener,noreferrer') }] : []),
  ];

  return (
    <dialog ref={dlg} class="reader" aria-labelledby="reader-title" onClose={closeReader} onKeyDown={onKey}>
      {r && <div ref={surface} class={'reader__surface' + (chrome ? '' : ' reader__surface--immersive')}>
        <div class="reader__bar">
          <Button variant="secondary" size="sm" icon="close" onClick={closeReader}>Fermer</Button>
          <div class="reader__titles"><strong id="reader-title">{title}</strong><small>{KIND_LABEL[req.kind]}</small></div>
          <div class="reader__tools">
            {chap && <>
              <Button class="reader__chap" variant="secondary" size="sm" icon="back" disabled={!prev} aria-label="Chapitre précédent" onClick={() => openNeighbour(-1)}>Chapitre</Button>
              <Button class="reader__chap" variant="secondary" size="sm" disabled={!next} aria-label="Chapitre suivant" onClick={() => openNeighbour(1)}>Chapitre<Icon name="next" size={16} /></Button>
            </>}
            <Menu label="Réglages de lecture" icon="settings" items={menu} align="end" size="sm">Réglages</Menu>
          </div>
        </div>
        {fullscreenError && <p class="reader__note" role="status">{fullscreenError}</p>}
        {note && <p class="reader__note" role="status">{note}</p>}
        <div ref={body} class={'reader__body' + (paged ? ' reader__body--paged' : ' reader__body--scroll')} tabIndex={0} onScroll={onScroll} onClick={onTap}
          onTouchStart={e => { touchX.current = e.touches.length === 1 ? e.touches[0].clientX : null; }}
          onTouchEnd={e => { if (touchX.current === null || !paged) return; const dx = e.changedTouches[0].clientX - touchX.current; touchX.current = null; if (Math.abs(dx) > 60) step(dx < 0 ? 1 : -1); }}>
          {r.error && <p class="reader__missing" role="alert">{r.error}</p>}
          {r.info && !r.info.pages && (r.info.pdf ? <iframe class="reader__pdf" src={r.info.pdf} title="Lecteur PDF" /> : <p class="reader__note">Aucune page à afficher.</p>)}
          {r.info?.pages > 0 && (paged ? <PagedView r={r} /> : <>
            <ScrollPages r={r} bodyRef={body} />
            {next && !r.info.collecting && !r.info.capture_error && <div class="reader__end"><strong>Chapitre terminé</strong><Button variant="accent" onClick={() => openNeighbour(1)}>Chapitre suivant ›</Button></div>}
          </>)}
        </div>
        {total > 0 && <>
          <p class="reader__pill" aria-hidden="true">Page {where} / {total}{r.info.collecting ? ' disponibles' : ''}</p>
          {!r.info.collecting && !r.info.capture_error && <div class="reader__mini" aria-hidden="true" style={{ width: `${(shown[shown.length - 1] + 1) / total * 100}%` }} />}
          <div class={'reader__pager' + (rtl ? ' reader__pager--rtl' : '')}>
            <Button variant="secondary" size="sm" iconOnly icon={rtl ? 'next' : 'back'} aria-label="Page précédente" disabled={r.page === 0} onClick={() => (paged ? turn(-1) : setPage(r.page - 1))} />
            <input type="range" class="reader__slider" min="0" max={total - 1} value={r.page} dir={rtl ? 'rtl' : 'ltr'} aria-label="Page"
              aria-valuetext={`Page ${where} sur ${total}${r.info.collecting ? ' disponibles' : ''}`} onInput={e => jump(Number(e.currentTarget.value))} />
            <span class="reader__count" role="status">{where} / {total}{r.info.collecting ? ' disponibles' : ''}</span>
            <Button variant="secondary" size="sm" iconOnly icon={rtl ? 'back' : 'next'} aria-label="Page suivante" disabled={r.page >= total - 1 || (double && shown[shown.length - 1] >= total - 1)} onClick={() => (paged ? turn(1) : setPage(r.page + 1))} />
          </div>
        </>}
      </div>}
    </dialog>
  );
}
