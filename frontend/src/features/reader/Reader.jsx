import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import { Button, Icon, Menu } from '../../components/ui/index.js';
import { ReadKind } from '../../lib/contracts.js';
import { spreadPages, spreadStep } from '../../lib/logic.js';
import { revision, setting } from '../../lib/store.js';
import { useMedia } from '../../lib/useMedia.js';
import { current } from '../series/store.js';
import { closeReader, neighbour, openNeighbour, pageUrl, reader, saveProgress, setPage } from './reader.js';
import { ReaderSettings } from './ReaderSettings.jsx';
import { useAutoHide } from './useAutoHide.js';
import './reader.css';

const KIND_LABEL = { book: 'Livre téléchargé', images: 'Images enregistrées', preview: 'Aperçu en ligne (non téléchargé)' };
const SCROLL_WINDOW = 8;
const DOUBLE_SCREEN = '(min-width: 700px) and (orientation: landscape)';  // « Auto » : deux pages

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
        if (w > 0 && h > 0 && onRatio) onRatio(index, w, h);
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
  const rememberRatio = (idx, w, h) => { ratios.current.set(idx, `${w} / ${h}`); };
  return Array.from({ length: info.pages }, (_, i) => {
    const dist = Math.abs(i - page);
    if (dist > SCROLL_WINDOW) {
      return <div key={i} data-i={i} class="reader__slot" style={{ aspectRatio: ratios.current.get(i) || '2 / 3' }} />;
    }
    return <ReaderImage key={i} req={req} index={i} total={info.pages} loading={dist <= 2 ? 'eager' : 'lazy'} onRatio={rememberRatio} />;
  });
}

/** Page par page : une page, ou deux côte à côte (la première à droite en lecture vers la gauche). */
function PagedView({ r, bodyRef, double, rtl, wide, onSize }) {
  const { info, req, page, view } = r, total = info.pages;
  const shown = double ? spreadPages(page, total, view.cover, wide) : [page];
  const order = rtl ? [...shown].reverse() : shown;
  // Un grand format commence en haut, du côté où la lecture débute.
  const align = () => { const b = bodyRef.current; if (b) b.scrollLeft = rtl ? b.scrollWidth : 0; };
  useLayoutEffect(() => { if (bodyRef.current) bodyRef.current.scrollTop = 0; align(); }, [page, req, view.fit, double, rtl]);
  useEffect(() => {
    const next = double ? spreadStep(page, 1, total, view.cover, wide) : page + 1;
    const previous = double ? spreadStep(page, -1, total, view.cover, wide) : page - 1;
    for (const i of new Set([next, next + 1, previous])) {
      if (i < 0 || i >= total || shown.includes(i)) continue;
      const image = new Image();
      image.onload = () => onSize(i, image.naturalWidth, image.naturalHeight);  // une planche large est connue avant d’arriver
      image.src = pageUrl(req, i);
    }
  }, [page, req, total, double, view.cover, wide]);
  return (
    <div class={'reader__spread' + (double ? ' reader__spread--double' : '') + (order.length > 1 ? '' : ' reader__spread--solo')}>
      {order.map(i => <ReaderImage key={i} req={req} index={i} total={total} className="reader__page" loading="eager"
        onRatio={(index, w, h) => { onSize(index, w, h); align(); }} />)}
    </div>
  );
}

/** Lecteur plein écran (fenêtre modale native), clavier et balayage tactile. */
export function Reader() {
  revision.value;  // un réglage général a changé
  const r = reader.value, dlg = useRef(null), surface = useRef(null), body = useRef(null), touchX = useRef(null), tick = useRef(false), swiped = useRef(0);
  useEffect(() => {
    const d = dlg.current;
    if (r && !d.open) d.showModal();
    if (!r && d.open) d.close();
  }, [!!r]);
  useEffect(() => { if (r?.info) body.current?.focus({ preventScroll: true }); }, [r?.req, !!r?.info]);

  const view = r?.view, auto = useMedia(DOUBLE_SCREEN);
  const cur = current.value, paged = Boolean(r?.info?.pages && view.layout !== 'vertical');
  const double = paged && (view.layout === 'double' || (view.layout === 'auto' && auto)), rtl = paged && view.direction === 'rtl';
  // Planches larges découvertes au chargement : elles s’affichent seules en double page.
  const [sizes, setSizes] = useState({ req: null, wide: new Set() });
  const wide = sizes.req === r?.req ? sizes.wide : undefined;
  const onSize = (i, w, h) => {
    if (w <= h) return;
    setSizes(s => s.req === r.req ? (s.wide.has(i) ? s : { req: r.req, wide: new Set(s.wide).add(i) }) : { req: r.req, wide: new Set([i]) });
  };
  const [ended, setEnded] = useState(false), [settings, setSettings] = useState(false);
  useEffect(() => { setEnded(false); }, [r?.req, r?.page, view?.layout]);
  useEffect(() => { if (!r) setSettings(false); }, [!!r]);
  const following = r && neighbour(1), canEnd = Boolean(paged && following && !r.info.collecting && !r.info.capture_error);
  // d : +1 page suivante, -1 précédente, dans le sens de lecture ; après la dernière, l’écran de fin propose la suite.
  function turn(d) {
    if (ended) { if (d < 0) setEnded(false); return; }
    const target = double ? spreadStep(r.page, d, r.info.pages, view.cover, wide) : Math.max(0, Math.min(r.info.pages - 1, r.page + d));
    const last = double ? spreadPages(r.page, r.info.pages, view.cover, wide).includes(r.info.pages - 1) : r.page >= r.info.pages - 1;
    if (d > 0 && last) { if (canEnd) setEnded(true); return; }
    setPage(target);
  }
  const step = d => turn(rtl ? -d : d);
  const [fullscreenError, setFullscreenError] = useState(''), [chrome, setChrome] = useState(true);
  useEffect(() => { setChrome(true); }, [r?.req]);
  const autoHide = setting('autohide', 'off') === 'on';
  const reveal = useAutoHide({ enabled: autoHide && Boolean(r?.info?.pages), chrome, setChrome, keep: settings, surface, req: r?.req });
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
    if (settings && e.key === 'Escape') { e.preventDefault(); setSettings(false); return; }
    if (!r || /^(SELECT|INPUT|TEXTAREA)$/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    if (paged && k === 'ArrowRight') step(1);
    else if (paged && k === 'ArrowLeft') step(-1);
    else if (paged && k === ' ' && e.target.tagName !== 'BUTTON' && !canScroll(e.shiftKey)) turn(e.shiftKey ? -1 : 1);
    else if (paged && k === 'Home') setPage(0);
    else if (paged && k === 'End') setPage(r.info.pages - 1);
    else if (k === 'n' || k === 'N') openNeighbour(1);
    else if (k === 'p' || k === 'P') openNeighbour(-1);
    else if (k === 'f' || k === 'F') toggleFull();
    else return;
    e.preventDefault();
  }
  // Planche plus haute que l’écran : Espace la fait d’abord défiler.
  function canScroll(up) {
    const b = body.current; if (!b) return false;
    return up ? b.scrollTop > 4 : b.scrollTop + b.clientHeight < b.scrollHeight - 4;
  }
  // Défilement : mémorise la page visible.
  function onScroll() {
    if (paged || tick.current || !r) return;
    tick.current = true;
    requestAnimationFrame(() => {
      tick.current = false;
      const b = body.current; if (!b || reader.value?.req !== r.req || reader.value.view.layout !== 'vertical' || !r.info?.pages) return;
      const top = b.getBoundingClientRect().top; let idx = 0;
      for (const el of b.querySelectorAll('[data-i]')) { idx = Number(el.dataset.i); if (el.getBoundingClientRect().bottom > top + 10) break; }
      if (idx !== reader.value.page) { reader.value = { ...reader.value, page: idx }; saveProgress(); }
    });
  }

  // Un toucher ou un clic au centre masque ou affiche les commandes ; en page par page, les bords tournent les pages.
  function onTap(e) {
    if (!r?.info?.pages || e.target.closest('button, a, select, input, iframe')) return;
    if (Date.now() - swiped.current < 400) return;
    if (settings) { setSettings(false); return; }
    const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width;
    if (paged && x < .3) step(-1);
    else if (paged && x > .7) step(1);
    else setChrome(c => !c);
  }
  const jump = p => {
    setEnded(false);
    setPage(p);
    if (!paged) requestAnimationFrame(() => body.current?.querySelector(`[data-i="${p}"]`)?.scrollIntoView({ block: 'start', behavior: 'instant' }));
  };

  const req = r?.req, chap = req?.chapter, prev = r && neighbour(-1), next = r && neighbour(1);
  const bookmarks = r?.info?.bookmarks || [];
  const sourceUrl = r?.info?.source_url || (chap && cur?.urls?.[chap]);
  const title = req ? req.title || (chap ? `${cur?.title} · chapitre ${chap}` : cur?.title) : '';
  const total = r?.info?.pages || 0;
  const shown = r && total ? (double ? spreadPages(r.page, total, view.cover, wide) : [r.page]) : [];
  const where = shown.length > 1 ? `${shown[0] + 1}–${shown[1] + 1}` : String(shown[0] + 1);
  const note = !r ? '' : r.info?.capture_error ? `Collecte interrompue : ${r.info.capture_error}` : r.info?.collecting ? 'Collecte des planches en cours…' : !r.info && !r.error ? (r.req.kind === ReadKind.PREVIEW && r.req.source ? `Chargement de l’aperçu depuis ${r.req.source}… cela peut prendre une minute la première fois.` : 'Chargement…') :
    r.info && !r.info.pages && r.info.pdf ? 'Ce livre existe seulement en PDF : lecteur du navigateur.' : '';
  const menu = !r ? [] : [
    ...(chap ? [{ label: '‹ Chapitre précédent', onSelect: () => openNeighbour(-1), disabled: !prev }, { label: 'Chapitre suivant ›', onSelect: () => openNeighbour(1), disabled: !next }].filter(i => !i.disabled) : []),
    ...(bookmarks.length ? [{ separator: true }, { heading: 'Aller à' }, ...bookmarks.map(m => ({ label: m.title, onSelect: () => jump(m.page) }))] : []),
    ...(chap || bookmarks.length ? [{ separator: true }] : []),
    { label: 'Plein écran', icon: 'fullscreen', onSelect: toggleFull },
    ...(sourceUrl ? [{ label: 'Voir sur le site', icon: 'external', onSelect: () => window.open(sourceUrl, '_blank', 'noopener,noreferrer') }] : []),
  ];

  return (
    <dialog ref={dlg} class="reader" aria-labelledby="reader-title" onClose={closeReader} onKeyDown={onKey}
      onCancel={e => { if (settings) { e.preventDefault(); setSettings(false); } }}>
      {r && <div ref={surface} class={'reader__surface' + (chrome ? '' : ' reader__surface--immersive')} {...reveal}>
        <div class="reader__bar">
          <Button variant="secondary" size="sm" icon="close" onClick={closeReader}>Fermer</Button>
          <div class="reader__titles"><strong id="reader-title">{title}</strong><small>{KIND_LABEL[req.kind]}</small></div>
          <div class="reader__tools">
            {chap && <>
              <Button class="reader__chap" variant="secondary" size="sm" icon="back" disabled={!prev} aria-label="Chapitre précédent" onClick={() => openNeighbour(-1)}>Chapitre</Button>
              <Button class="reader__chap" variant="secondary" size="sm" disabled={!next} aria-label="Chapitre suivant" onClick={() => openNeighbour(1)}>Chapitre<Icon name="next" size={16} /></Button>
            </>}
            {total > 0 && <Button variant="secondary" size="sm" iconOnly icon="sliders" aria-label="Affichage" title="Affichage" aria-expanded={String(settings)}
              onClick={() => { setSettings(o => !o); setChrome(true); }} />}
            <Menu label="Plus d’actions de lecture" icon="more" items={menu} align="end" size="sm" iconOnly />
          </div>
        </div>
        {fullscreenError && <p class="reader__note" role="status">{fullscreenError}</p>}
        {note && <p class="reader__note" role="status">{note}</p>}
        <div ref={body} class={'reader__body' + (paged ? ' reader__body--paged' : ' reader__body--scroll') + ` reader__body--fit-${view.fit}`} tabIndex={0} onScroll={onScroll} onClick={onTap}
          onTouchStart={e => { touchX.current = e.touches.length === 1 ? e.touches[0].clientX : null; }}
          onTouchEnd={e => { if (touchX.current === null || !paged || e.currentTarget.scrollWidth > e.currentTarget.clientWidth + 4) return; const dx = e.changedTouches[0].clientX - touchX.current; touchX.current = null; if (Math.abs(dx) > 60) { swiped.current = Date.now(); step(dx < 0 ? 1 : -1); } }}>
          {r.error && <p class="reader__missing" role="alert">{r.error}</p>}
          {r.info && !r.info.pages && (r.info.pdf ? <iframe class="reader__pdf" src={r.info.pdf} title="Lecteur PDF" /> : <p class="reader__note">Aucune page à afficher.</p>)}
          {r.info?.pages > 0 && (paged ? (ended
            ? <div class="reader__end"><strong>Chapitre terminé</strong><Button variant="accent" onClick={() => openNeighbour(1)}>Chapitre suivant ›</Button></div>
            : <PagedView r={r} bodyRef={body} double={double} rtl={rtl} wide={wide} onSize={onSize} />) : <>
            <ScrollPages r={r} bodyRef={body} />
            {following && !r.info.collecting && !r.info.capture_error && <div class="reader__end"><strong>Chapitre terminé</strong><Button variant="accent" onClick={() => openNeighbour(1)}>Chapitre suivant ›</Button></div>}
          </>)}
        </div>
        {total > 0 && <>
          <p class="reader__pill" aria-hidden="true">Page {where} / {total}{r.info.collecting ? ' disponibles' : ''}</p>
          {!r.info.collecting && !r.info.capture_error && <div class="reader__mini" aria-hidden="true" style={{ width: `${(shown[shown.length - 1] + 1) / total * 100}%` }} />}
          <div class="reader__dock">
          {settings && <ReaderSettings view={view} />}
          <div class={'reader__pager' + (rtl ? ' reader__pager--rtl' : '')}>
            <Button variant="secondary" size="sm" iconOnly icon={rtl ? 'next' : 'back'} aria-label="Page précédente" disabled={r.page === 0 && !ended} onClick={() => (paged ? turn(-1) : setPage(r.page - 1))} />
            <input type="range" class="reader__slider" min="0" max={total - 1} value={r.page} dir={rtl ? 'rtl' : 'ltr'} aria-label="Page"
              aria-valuetext={`Page ${where} sur ${total}${r.info.collecting ? ' disponibles' : ''}`} onInput={e => jump(Number(e.currentTarget.value))} />
            <span class="reader__count" role="status">{where} / {total}{r.info.collecting ? ' disponibles' : ''}</span>
            <Button variant="secondary" size="sm" iconOnly icon={rtl ? 'back' : 'next'} aria-label="Page suivante" disabled={shown[shown.length - 1] >= total - 1 && (ended || !canEnd)} onClick={() => (paged ? turn(1) : setPage(r.page + 1))} />
          </div>
          </div>
        </>}
      </div>}
    </dialog>
  );
}
