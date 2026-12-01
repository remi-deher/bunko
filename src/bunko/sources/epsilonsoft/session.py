"""Accès EpsilonSoft avec Botasaurus sur un affichage virtuel hors écran."""

import atexit
import re
import time
from decimal import Decimal
from urllib.parse import urlparse

from bunko.browser.session import BrowserSession
from bunko.download.images import atomic_target, valid_image
from bunko.download.progress import noop


class EpsilonSession:
    """Navigation, découverte et capture propres à EpsilonSoft."""

    def __init__(self):
        self.browser = BrowserSession()
        self._chapter_lists = {}

    def navigate(self, url):
        try:
            self.browser.navigate(url, cloudflare=True)
        except Exception as exc:
            raise RuntimeError(f'accès EpsilonSoft impossible : {exc}') from exc

    def close(self):
        self.browser.close()

    DENIED = re.compile(
        r'sorry, you have been blocked|access denied|error 1020|error 1015|you are being rate limited|accès refusé|accès interdit|403 forbidden',
        re.I,
    )
    CHALLENGE = re.compile(
        r'un instant|just a moment|vérification de sécurité|security verification|checking your browser|verify you are human|vérifiez que vous êtes un humain',
        re.I,
    )

    @classmethod
    def classify(cls, text):
        """'denied' : refus explicite ; 'challenge' : vérification affichée ; 'loading' : autre."""
        if cls.DENIED.search(text):
            return 'denied'
        if cls.CHALLENGE.search(text):
            return 'challenge'
        return 'loading'

    def discover(self, url, progress=None, timeout=90, interval=2):
        """Découvre les chapitres dans la même session de navigateur, sans recharger la page.
        `progress(phase=..., found=...)` reçoit l'état courant (open, challenge, loading, pages)."""
        progress = progress or (lambda **kw: None)
        if url in self._chapter_lists:
            return self._chapter_lists[url].copy()
        started = time.monotonic()
        progress(phase='open')
        self.navigate(url)
        # La liste arrive après l'interface, et une vérification de sécurité peut être
        # affichée un moment : contrôle régulier sans recharger la page.
        while True:
            try:
                state = self.browser.evaluate("""return {count: [...document.querySelectorAll('a')].filter(x=>x.href.includes('/chapter/')).length,
                    title: document.title, text: document.body ? document.body.innerText.slice(0, 1000) : ''}""")
            except Exception:
                state = {'count': 0, 'title': '', 'text': ''}  # page en cours de remplacement
            # Le premier lien peut être le raccourci « lire » ; attendre la liste réelle.
            if state.get('count', 0) >= 2:
                break
            kind = self.classify(state.get('title', '') + ' ' + state.get('text', ''))
            if kind == 'denied':
                raise RuntimeError('EpsilonSoft a explicitement refusé l’accès ; inutile d’insister, réessayez plus tard')
            progress(phase=kind)
            if time.monotonic() - started >= timeout:
                if kind == 'challenge':
                    raise RuntimeError(
                        f'l’accès n’a pas été obtenu : la vérification de sécurité est toujours affichée après {timeout} secondes'
                    )
                raise RuntimeError(f'la liste des chapitres ne s’est pas chargée après {timeout} secondes')
            time.sleep(interval)
        result, previous = {}, None
        for _ in range(200):
            state = self.browser.evaluate("""let a=[...document.querySelectorAll('a')].filter(x=>x.href.includes('/chapter/'));
              let b=a.at(-1)?.parentElement?.nextElementSibling?.querySelectorAll('button');
              return {links:a.map(x=>x.href),buttons:b?.length||0,nextDisabled:b?.length?b[b.length-1].disabled:null}""")
            links = state.get('links', [])
            if not links:
                if self.browser.evaluate(
                    'return /un instant|just a moment|vérification de sécurité|security verification/i.test(document.title+" "+document.body.innerText.slice(0,400))'
                ):
                    raise RuntimeError(
                        'EpsilonSoft affiche une vérification de sécurité Cloudflare que l’application ne contourne pas ; réessayez plus tard'
                    )
                raise RuntimeError('liste des chapitres EpsilonSoft introuvable')
            if tuple(links) == previous:
                raise RuntimeError('pagination bloquée : liste incomplète')
            previous = tuple(links)
            progress(phase='pages', found=len(links))
            for link in links:
                parsed = urlparse(link)
                if parsed.hostname != 'epsilonsoft.to' or not parsed.path.startswith(
                    urlparse(url).path.rstrip('/') + '/chapter/'
                ):
                    continue
                match = re.search(r'(?:chapitre|chapter)-(\d+(?:[.-]\d+)?)(?=$|[^0-9])', parsed.path, re.I)
                if not match:
                    raise RuntimeError('numéro de chapitre EpsilonSoft non reconnu')
                number = Decimal(match.group(1).replace('-', '.'))
                if number in result and result[number] != link:
                    raise RuntimeError(f'chapitre {number} ambigu')
                result[number] = link
            if not state.get('buttons') or state.get('nextDisabled'):
                self._chapter_lists[url] = result.copy()
                return result
            self.browser.evaluate("""let a=[...document.querySelectorAll('a')].filter(x=>x.href.includes('/chapter/'));
              let b=a.at(-1).parentElement.nextElementSibling.querySelectorAll('button');b[b.length-1].click()""")
            for _ in range(50):
                time.sleep(0.2)
                current = self.browser.evaluate(
                    'return [...document.querySelectorAll("a")].filter(x=>x.href.includes("/chapter/")).map(x=>x.href)'
                )
                if tuple(current) != previous:
                    break
            else:
                raise RuntimeError('échec du chargement de la page suivante')
        raise RuntimeError('limite de pagination atteinte')

    def capture(self, url, folder, limit=None, progress=None):
        progress = progress or noop
        self.navigate(url)
        time.sleep(6)
        height = 2400
        self.browser.set_viewport(1280, height)
        time.sleep(3)
        self.browser.hide_fixed_overlays()
        for _ in range(20):
            groups = self.browser.closed_canvas_groups()
            if len(groups) == 1:
                break
            time.sleep(1)
        if len(groups) != 1:
            raise RuntimeError('images du lecteur introuvables ou structure ambiguë')
        nodes = groups[0]
        if limit is not None:
            nodes = nodes[:limit]
        folder.mkdir(parents=True, exist_ok=True)
        images = []
        for index, node in enumerate(nodes, 1):
            path = folder / f'{index:03d}.png'
            if path.is_file() and valid_image(path):
                images.append(path)
                print(f'  {index:03d}/{len(nodes):03d} : déjà présente', flush=True)
                progress(event='image', image=index, images=len(nodes))
                continue
            try:
                raw, height = self.browser.capture_stable_canvas(node, viewport_height=height)
            except RuntimeError as exc:
                raise RuntimeError(f'page {index}/{len(nodes)} : {exc}') from exc
            atomic_target(path, lambda temp: temp.write_bytes(raw))
            images.append(path)
            print(f'  {index:03d}/{len(nodes):03d} : enregistrée', flush=True)
            progress(event='image', image=index, images=len(nodes))
        return images, 0


_session = None
_atexit_registered = False


def session():
    global _session, _atexit_registered
    if _session is not None:
        alive = getattr(_session.browser, 'is_alive', None)
        if callable(alive) and not alive():
            _session.close()
            _session = None
    if _session is None:
        _session = EpsilonSession()
        if not _atexit_registered:
            atexit.register(lambda: _session and _session.close())
            _atexit_registered = True
    return _session
