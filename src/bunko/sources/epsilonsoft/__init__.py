"""EpsilonSoft : Cloudflare impose un navigateur (Botasaurus, session partagée)."""

import base64
import json
import re
import time
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from bunko.sources import register
from bunko.sources.base import Source, safe_cover

BASE = 'https://epsilonsoft.to'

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


class InertiaPage(HTMLParser):
    """Données JSON placées dans l'attribut data-page de l'application."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.data = None

    def handle_starttag(self, tag, attrs):
        import json

        attrs = dict(attrs)
        if attrs.get('id') == 'app' and attrs.get('data-page'):
            try:
                self.data = json.loads(attrs['data-page'])
            except (ValueError, TypeError) as exc:
                raise RuntimeError('données de la page EpsilonSoft invalides') from exc


def epsilon_data(content):
    reader = InertiaPage()
    reader.feed(content.decode('utf-8', errors='replace'))
    if not isinstance(reader.data, dict):
        raise RuntimeError('données EpsilonSoft introuvables : page protégée ou structure modifiée')
    return reader.data


def epsilon_images(content):
    props = epsilon_data(content).get('props', {})
    data = props.get('data', {}) if isinstance(props, dict) else {}
    urls = data.get('signed_urls') if isinstance(data, dict) else None
    if not isinstance(urls, list) or not urls:
        raise RuntimeError(
            'EpsilonSoft charge désormais les images dans son lecteur ; cette version du script ne peut pas encore les récupérer'
        )
    if any(not isinstance(url, str) or urlparse(url).scheme != 'https' or not urlparse(url).hostname for url in urls):
        raise RuntimeError('adresse d’image EpsilonSoft invalide')
    if len(set(urls)) != len(urls):
        raise RuntimeError('liste EpsilonSoft ambiguë : adresses d’images dupliquées')
    return urls


def epsilon_chapters(content, series_url):
    props = epsilon_data(content).get('props', {})
    series = props.get('serie', {}) if isinstance(props, dict) else {}
    chapters = series.get('chapters') if isinstance(series, dict) else None
    if not isinstance(chapters, list):
        raise RuntimeError(
            'EpsilonSoft charge désormais les chapitres depuis son interface ; cette version du script ne peut pas encore les récupérer'
        )
    result = {}
    for chapter in chapters:
        if not isinstance(chapter, dict):
            raise RuntimeError('données de chapitre EpsilonSoft invalides')
        slug = chapter.get('slug')
        title = str(chapter.get('title') or '')
        match = re.search(r'(?:chapitre|chapter)\s*[-:]?\s*(\d+(?:[.,]\d+)?)', title, re.I)
        if not match and isinstance(slug, str):
            match = re.search(r'(?:chapitre|chapter)-(\d+(?:[.-]\d+)?)(?:$|[^0-9.-])', slug, re.I)
        if not match or not isinstance(slug, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', slug):
            raise RuntimeError(f'chapitre EpsilonSoft non reconnu : {title or "sans titre"}')
        number = Decimal(match.group(1).replace(',', '.').replace('-', '.'))
        url = series_url.rstrip('/') + '/chapter/' + slug
        if number in result and result[number] != url:
            raise RuntimeError(f'plusieurs chapitres EpsilonSoft portent le numéro {number}')
        result[number] = url
    return result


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
    can_preview = True  # par capture dans le navigateur (voir `preview_capture`), pas par adresses d'images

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
                    title = ' '.join(link['title'].split())
                    if parsed and title:
                        canonical, _ = parsed
                        hit = {'url': canonical, 'title': title[:120], 'source': self.name}
                        cover = safe_cover(link.get('cover'), canonical)
                        if cover:
                            hit['cover'] = cover
                        if str(link.get('chapters') or '').isdigit():
                            hit['chapters'] = int(link['chapters'])
                        results.setdefault(canonical, hit)
                if results or state.get('empty'):
                    return list(results.values())
            if time.monotonic() >= end:
                session.cleared = False
                if kind == 'challenge':
                    raise RuntimeError('La vérification Cloudflare empêche l’accès à la bibliothèque EpsilonSoft.')
                raise RuntimeError('La bibliothèque EpsilonSoft n’a pas chargé ses résultats à temps.')
            time.sleep(0.2)

    def search(self, q, timeout=30):
        """Conserve les correspondances par titre, auteur ou artiste renvoyées par la bibliothèque."""
        return self._library(q, timeout)

    def warm(self, timeout=45):
        self._library(None, timeout)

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
            return {'cover': None, 'title': None}

    def discover(self, series_url, pause=0, progress=None, stop=None):
        try:
            return _session().discover(series_url, progress=progress, stop=stop)
        except Exception as exc:
            raise RuntimeError(f'découverte EpsilonSoft impossible : {exc}') from exc

    def download_chapter(self, label, page, root, pause, ignore_error=False, progress=None):
        try:
            return _session().capture(page, root / label, progress=progress)
        except Exception as exc:
            raise RuntimeError(f'lecture EpsilonSoft impossible : {exc}') from exc

    def preview_capture(self, page, folder):
        """Enregistre les planches du chapitre (fichiers déchiffrés) dans `folder` pour l'aperçu ; renvoie leur nombre."""
        try:
            return len(_session().capture(page, Path(folder)))
        except Exception as exc:
            raise RuntimeError(f'aperçu EpsilonSoft impossible : {exc}') from exc

    def chapter_image_urls(self, page, content):
        return epsilon_images(content)

    def browser_image(self, url, max_bytes, timeout=20):
        """Octets d'une image du site (couverture), lus par une page d'EpsilonSoft dans le navigateur : Cloudflare refuse le
        serveur, mais pas le navigateur qui a passé sa vérification (voir `BrowserImageSource`)."""
        if not url.startswith('https://') or not self.serves_image(url):
            raise RuntimeError('image hors du domaine d’EpsilonSoft')
        browser = _session().browser
        if browser.evaluate('return location.origin') != BASE:
            self.warm()  # le `fetch` doit partir d'une page du site (même origine, cookie de la vérification)
        browser.evaluate(IMAGE_START % {'url': json.dumps(url), 'max': max_bytes})
        end = time.monotonic() + timeout
        while True:
            result = browser.evaluate(IMAGE_READ % {'url': json.dumps(url)})
            if result:
                break
            if time.monotonic() >= end:
                raise RuntimeError('l’image EpsilonSoft n’est pas arrivée à temps')
            time.sleep(0.05)
        if result.get('error'):
            raise RuntimeError(f'image EpsilonSoft illisible : {result["error"]}')
        if result.get('status') != 200:
            raise RuntimeError(f'image EpsilonSoft refusée (HTTP {result.get("status")})')
        if result.get('size', 0) > max_bytes:
            raise RuntimeError('image EpsilonSoft trop volumineuse')
        return base64.b64decode(result.get('b64', ''))


register(EpsilonSoft())
