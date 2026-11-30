"""EpsilonSoft : Cloudflare impose un navigateur (Botasaurus, session partagée)."""

import re
import time
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urlencode, urlparse

from bunko.sources import register
from bunko.sources.base import Source, safe_cover

BASE = 'https://epsilonsoft.to'

POLL = """var s=window.__bunkoStale;var t=document.body?document.body.innerText:'';
return {stale:!!s,app:!!document.querySelector('#app'),found:[...document.links].some(a=>a.pathname.startsWith("/serie/")),
 failed:/could not be loaded|impossible de charger/i.test(t),none:/no series found|aucune série/i.test(t)}"""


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

    def parse_url(self, parsed):
        match = re.fullmatch(r'/serie/([a-zA-Z0-9-]+)/?', parsed.path)
        if not match:
            return None
        slug = match.group(1).lower()
        return f'{BASE}/serie/{slug}', f'{self.slug_prefix}{slug}'

    def search(self, q, timeout=30):
        """La première navigation passe la vérification Cloudflare, les suivantes sont presque instantanées."""
        s = _session()
        try:
            s.browser.evaluate(
                'window.__bunkoStale=1'
            )  # une page de l'ancienne recherche ne doit pas être prise pour la nouvelle
        except Exception:
            pass
        s.navigate(BASE + '/library?' + urlencode({'search': q}))
        end = time.monotonic() + timeout
        st = {}
        while time.monotonic() < end:
            try:
                st = s.browser.evaluate(POLL) or {}
            except Exception:
                st = {}  # page en cours de remplacement
            if not st.get('stale') and (st.get('found') or st.get('failed') or st.get('none')):
                break
            time.sleep(0.15)
        if not st.get('app'):
            raise RuntimeError('EpsilonSoft a bloqué la recherche ou ne répond pas')
        if st.get('failed'):
            raise RuntimeError('EpsilonSoft n’a pas chargé ses résultats ; réessayez plus tard')
        links = s.browser.evaluate(
            """return [...document.querySelectorAll('a[href^="/serie/"]')].map(a=>({url:a.href,title:a.innerText.trim()})).filter(x=>x.title && !x.url.includes('/chapter/'))"""
        )
        out, seen = [], set()
        for x in links:
            title = ' '.join(x['title'].split())
            u = x['url']
            if u not in seen and q.casefold() in title.casefold():
                out.append({'url': u, 'title': title[:120], 'source': self.name})
                seen.add(u)
        return out

    def warm(self, timeout=45):
        """Ouvre EpsilonSoft et attend que la page soit réellement affichée : la vérification Cloudflare est alors passée."""
        s = _session()
        s.navigate(BASE + '/library')
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if s.browser.evaluate('return !!document.querySelector("#app")'):
                    return
            except Exception:
                pass
            time.sleep(0.2)
        raise RuntimeError('EpsilonSoft n’a pas répondu au préchauffage')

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

    def discover(self, series_url, pause=0, progress=None):
        try:
            return _session().discover(series_url, progress=progress)
        except Exception as exc:
            raise RuntimeError(f'découverte EpsilonSoft impossible : {exc}') from exc

    def download_chapter(self, label, page, root, pause, ignore_error=False, progress=None):
        try:
            return _session().capture(page, root / label, progress=progress)
        except Exception as exc:
            raise RuntimeError(f'lecture EpsilonSoft impossible : {exc}') from exc

    def chapter_image_urls(self, page, content):
        return epsilon_images(content)


register(EpsilonSoft())
