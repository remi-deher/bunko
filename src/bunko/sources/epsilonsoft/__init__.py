"""EpsilonSoft : Cloudflare impose un navigateur (Botasaurus, session partagée)."""

import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from bunko.contracts.settings import DEFAULT_PREVIEW_HEIGHT
from bunko.http import AccessDenied, FetchError, RemoteNotFound
from bunko.sources import register
from bunko.sources.base import Source, safe_cover, squash
from bunko.sources.contracts import empty_meta
from bunko.waiting import poll_until

BASE = 'https://epsilonsoft.to'
SEARCH_POLL_INTERVAL = 0.1

# `run_js` n'attend pas les promesses : on lance le `fetch` dans la page puis on relit son résultat.
IMAGE_START = r"""window.__bunkoImg = window.__bunkoImg || {};
const url = %(url)s, max = %(max)d; window.__bunkoImg[url] = null;
fetch(url, {credentials: 'include'}).then(async r => {
  const buf = new Uint8Array(await r.arrayBuffer());
  if (!r.ok || buf.length > max) { window.__bunkoImg[url] = {status: r.status, size: buf.length, b64: ''}; return; }
  let s = '';
  for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  window.__bunkoImg[url] = {status: r.status, size: buf.length, b64: btoa(s)};
}).catch(e => { window.__bunkoImg[url] = {error: String(e)}; });
return true;"""
IMAGE_READ = """const found = (window.__bunkoImg || {})[%(url)s] || null;
if (found) delete window.__bunkoImg[%(url)s];
return found;"""

LIBRARY_STATE = r"""
const app = document.querySelector('#app');
const library = app && (app.querySelector('main, [role=main]') || app);
const text = library?.innerText || '';
const links = library ? Array.from(library.querySelectorAll('a[href]'))
    .filter(a => a.origin === location.origin && /^\/serie\/[a-z0-9-]+\/?$/i.test(a.pathname)
        && !a.closest('nav, header, footer, aside'))
    .map(a => ({
        url: a.href,
        title: a.querySelector('h2, h3, h4')?.textContent.trim()
            || a.querySelector('img[alt]')?.alt.trim()
            || a.getAttribute('aria-label') || a.innerText.trim(),
        cover: a.querySelector('img')?.src || null,
        chapters: (/(\d+)\s*ch\b/i.exec(a.innerText) || [])[1] || null
    })) : [];
return {
    url: location.href,
    app: !!app,
    text: document.title + ' ' + (document.body?.innerText || '').slice(0, 1000),
    links: links.filter(link => link.title),
    failed: /could not be loaded|impossible de charger/i.test(text),
    empty: /no series found|aucune s[ée]rie|aucun r[ée]sultat|(?:^|\n)\s*0 s[ée]ries?\s*(?:$|\n)/i.test(text)
};
"""


def capture_summary(stats: dict) -> str:
    """« capture : 42 planches en 18.5 s (12 pas, fenêtre 2400 px) »."""
    return (
        f'capture : {stats.get("pages")} planches en {stats.get("seconds")} s '
        f'({stats.get("steps")} pas, fenêtre {stats.get("height")} px)'
    )


def _session():
    from bunko.sources.epsilonsoft.session import session

    return session()


class EpsilonSoft(Source):
    id = 'epsilonsoft'
    name = 'EpsilonSoft'
    short = 'EPS'
    hosts = ('epsilonsoft.to',)
    url_hint = 'epsilonsoft.to/serie/...'
    slug_prefix = 'epsilonsoft:'
    order = 1
    needs_browser = True
    failure_cooldown = True

    def parse_url(self, parsed):
        match = re.fullmatch(r'/serie/([a-zA-Z0-9-]+)/?', parsed.path)
        if not match:
            return None
        slug = match.group(1).lower()
        return f'{BASE}/serie/{slug}', f'{self.slug_prefix}{slug}'

    def _library(self, query, timeout):
        session = _session()
        url = BASE + '/library'
        if query is not None:
            url += '?' + urlencode({'search': query})
        # Session déjà passée : un simple chargement. Sinon, le contournement Cloudflare (lent) une fois.
        used_bypass = getattr(session, 'cleared', False) is not True
        session.browser.navigate(url, timeout=timeout if not used_bypass else max(timeout, 60), cloudflare=used_bypass)
        end = time.monotonic() + timeout
        while True:
            try:
                state = session.browser.evaluate(LIBRARY_STATE) or {}
            except Exception:
                state = {}  # Le document peut être remplacé pendant la navigation.
            address = urlparse(state.get('url', ''))
            on_library = (
                address.scheme == 'https'
                and address.netloc in self.hosts
                and address.path.rstrip('/') == '/library'
                and parse_qs(address.query).get('search') == ([query] if query is not None else None)
            )
            kind = session.classify(state.get('text', '')) if on_library and not state.get('app') else 'loading'
            if kind == 'challenge' and not used_bypass:
                session.cleared = False
                used_bypass = True
                session.browser.navigate(url, timeout=max(timeout, 60), cloudflare=True)
                end = time.monotonic() + timeout
                continue
            if kind == 'denied':
                session.cleared = False
                raise RuntimeError('Cloudflare a refusé l’accès à la bibliothèque EpsilonSoft.')
            if on_library and state.get('app'):
                session.cleared = True
                if query is None:
                    return []
                if state.get('failed'):
                    raise RuntimeError('EpsilonSoft n’a pas chargé les résultats de la bibliothèque.')
                results = {}
                for link in state['links']:
                    target = urlparse(link['url'])
                    if target.scheme != 'https' or target.netloc not in self.hosts:
                        continue
                    parsed = self.parse_url(target)
                    title = squash(link['title'])
                    if parsed and title:
                        canonical, _ = parsed
                        count = int(link['chapters']) if str(link.get('chapters') or '').isdigit() else None
                        results.setdefault(canonical, self.hit(canonical, title, link.get('cover'), chapters=count))
                if results or state.get('empty'):
                    return list(results.values())
            if time.monotonic() >= end:
                session.cleared = False
                if kind == 'challenge':
                    raise RuntimeError('La vérification Cloudflare empêche l’accès à la bibliothèque EpsilonSoft.')
                raise RuntimeError('La bibliothèque EpsilonSoft n’a pas chargé ses résultats à temps.')
            time.sleep(SEARCH_POLL_INTERVAL)

    def search(self, q, timeout=30):
        """Conserve les correspondances par titre, auteur ou artiste renvoyées par la bibliothèque."""
        return self._library(q, timeout)

    def warm(self, timeout=45):
        # Prépare le processus et Chrome pendant la saisie, sans navigation bloquant une recherche imminente.
        _session()

    def meta(self, url):
        try:
            return {
                'cover': safe_cover(
                    _session().browser.evaluate(
                        'var m=document.querySelector(\'meta[property="og:image"]\');return m?m.content:null'
                    ),
                    url,
                ),
                'title': None,
            }
        except Exception:
            return empty_meta()

    def discover(self, series_url, pause=0, progress=None, stop=None):
        try:
            return _session().discover(series_url, progress=progress, stop=stop)
        except Exception as exc:
            raise RuntimeError(f'découverte EpsilonSoft impossible : {exc}') from exc

    last_capture: dict | None = None  # chiffres de la dernière capture (planches, durée, pas, hauteur de fenêtre)

    def _capture(self, page, folder, progress=None, *, preview_height=None):
        session = _session()
        try:
            return session.capture(page, folder, progress=progress, viewport_height=preview_height)
        finally:
            self.last_capture = session.browser.last_collect
            if preview_height is not None:
                session.browser.reset_viewport()

    def download_chapter(self, label, page, root, pause, ignore_error=False, progress=None):
        try:
            result = self._capture(page, root / label, progress=progress)
        except Exception as exc:
            raise RuntimeError(f'lecture EpsilonSoft impossible : {exc}') from exc
        if self.last_capture:
            print(f'  {capture_summary(self.last_capture)}', flush=True)  # journal de la tâche
        return result

    def preview_capture(self, page, folder, *, height=DEFAULT_PREVIEW_HEIGHT):
        """Aperçu par capture (`CapturePreviewSource`) : le site ne donne pas d'adresses d'images lisibles. Enregistre les
        planches du chapitre (fichiers déchiffrés) dans `folder` ; renvoie leur nombre."""
        try:
            files, _ = self._capture(page, Path(folder), preview_height=height)
            return len(files)
        except Exception as exc:
            raise RuntimeError(f'aperçu EpsilonSoft impossible : {exc}') from exc

    def browser_image(self, url, max_bytes, timeout=20):
        """Octets d'une image du site (couverture), lus par une page d'EpsilonSoft dans le navigateur : Cloudflare refuse le
        serveur, mais pas le navigateur qui a passé sa vérification (voir `BrowserImageSource`)."""
        if not url.startswith('https://') or not self.serves_image(url):
            raise RuntimeError('image hors du domaine d’EpsilonSoft')
        browser = _session().browser
        if browser.evaluate('return location.origin') != BASE:
            self._library(None, 45)  # le `fetch` doit partir d'une page du site (même origine, cookie de la vérification)
        browser.evaluate(IMAGE_START % {'url': json.dumps(url), 'max': max_bytes})
        result = poll_until(
            lambda: browser.evaluate(IMAGE_READ % {'url': json.dumps(url)}),
            timeout,
            'l’image EpsilonSoft n’est pas arrivée à temps',
            interval=0.05,
        )
        if result.get('error'):
            raise RuntimeError(f'image EpsilonSoft illisible : {result["error"]}')
        status = result.get('status')
        if status != 200:
            error = AccessDenied if status == 403 else RemoteNotFound if status == 404 else FetchError
            raise error(f'image EpsilonSoft refusée (HTTP {status})')
        if result.get('size', 0) > max_bytes:
            raise RuntimeError('image EpsilonSoft trop volumineuse')
        return base64.b64decode(result.get('b64', ''))


register(EpsilonSoft())
