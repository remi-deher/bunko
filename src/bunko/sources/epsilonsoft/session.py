"""Accès EpsilonSoft avec Botasaurus sur un affichage virtuel hors écran."""

import atexit
import re
import time
from decimal import Decimal
from urllib.parse import urlparse

from bunko.browser.session import BrowserSession, capture_height
from bunko.contracts.settings import DEFAULT_PREVIEW_HEIGHT
from bunko.readers import save_canvas_pages, save_decoded_image, save_decoded_images, wait_for_canvas_group
from bunko.sources.base import add_unique
from bunko.waiting import CANCELLED, pause, poll_until

CANVAS_LOAD_TIMEOUT = 30


class EpsilonSession:
    """Navigation, découverte et capture propres à EpsilonSoft."""

    def __init__(self):
        self.browser = BrowserSession(source_id='epsilonsoft')
        self.cleared = False  # vrai après une page réelle : on ne rejoue plus le contournement Cloudflare

    def _cleared(self):
        return getattr(self, 'cleared', False) is True

    def _snippet(self):
        try:
            return (
                self.browser.evaluate('return (document.title||"")+" "+(document.body?document.body.innerText.slice(0,400):"")')
                or ''
            )
        except Exception:
            return ''

    def navigate(self, url, timeout=60):
        """Ouvre l'adresse. Le contournement Cloudflare n'est refait que tant que la session ne l'a pas passé,
        ou si la page rouverte est de nouveau une vérification."""
        bypass = not self._cleared()
        try:
            self.browser.navigate(url, timeout=timeout, cloudflare=bypass)
            if not bypass and self.classify(self._snippet()) == 'challenge':
                self.cleared = False
                self.browser.navigate(url, timeout=max(timeout, 60), cloudflare=True)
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

    def discover(self, url, progress=None, timeout=90, interval=0.25, stop=None):
        """Découvre les chapitres dans la même session de navigateur, sans recharger la page.
        `progress(phase=..., found=...)` reçoit l'état courant (open, challenge, loading, pages).
        `stop()` vrai interrompt l'attente (annulation)."""
        progress = progress or (lambda **kw: None)
        stop = stop or (lambda: False)
        started = time.monotonic()
        progress(phase='open')
        self.navigate(url)
        # La liste arrive après l'interface, et une vérification de sécurité peut être
        # affichée un moment : contrôle régulier sans recharger la page.
        while True:
            if stop():
                raise RuntimeError(CANCELLED)
            try:
                state = (
                    self.browser.evaluate("""return {count: [...document.querySelectorAll('a')].filter(x=>x.href.includes('/chapter/')).length,
                    title: document.title, text: document.body ? document.body.innerText.slice(0, 1000) : ''}""")
                    or {}
                )
            except Exception:
                state = {'count': 0, 'title': '', 'text': ''}  # page en cours de remplacement
            # Le premier lien peut être le raccourci « lire » ; attendre la liste réelle.
            if state.get('count', 0) >= 2:
                self.cleared = True
                break
            kind = self.classify(state.get('title', '') + ' ' + state.get('text', ''))
            if kind == 'denied':
                self.cleared = False
                raise RuntimeError('EpsilonSoft a explicitement refusé l’accès ; inutile d’insister, réessayez plus tard')
            progress(phase=kind)
            if time.monotonic() - started >= timeout:
                self.cleared = False
                if kind == 'challenge':
                    raise RuntimeError(
                        f'l’accès n’a pas été obtenu : la vérification de sécurité est toujours affichée après {timeout} secondes'
                    )
                raise RuntimeError(f'la liste des chapitres ne s’est pas chargée après {timeout} secondes')
            pause(interval, stop)
        result, previous = {}, None
        for _ in range(200):
            if stop():
                raise RuntimeError(CANCELLED)
            state = self.browser.evaluate("""let a=[...document.querySelectorAll('a')].filter(x=>x.href.includes('/chapter/'));
              let b=a.at(-1)?.parentElement?.nextElementSibling?.querySelectorAll('button');
              return {links:a.map(x=>x.href),labels:a.map(x=>x.innerText),buttons:b?.length||0,nextDisabled:b?.length?b[b.length-1].disabled:null}""")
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
            labels = state.get('labels', [])
            for index, link in enumerate(links):
                parsed = urlparse(link)
                if parsed.hostname != 'epsilonsoft.to' or not parsed.path.startswith(
                    urlparse(url).path.rstrip('/') + '/chapter/'
                ):
                    continue
                match = re.search(r'(?:chapitre|chapter)-(\d+(?:[.-]\d+)?)(?=$|[^0-9])', parsed.path, re.I)
                if not match and index < len(labels):
                    match = re.search(r'\b(?:chapitre|chapter|ch\.)\s*(\d+(?:[.,]\d+)?)(?![\d.,])', labels[index], re.I)
                if not match:
                    raise RuntimeError(f'numéro de chapitre EpsilonSoft non reconnu : {link}')
                add_unique(result, Decimal(match.group(1).replace('-', '.').replace(',', '.')), link, 'le chapitre')
            if not state.get('buttons') or state.get('nextDisabled'):
                if not result:
                    raise RuntimeError('aucun chapitre trouvé pour cette série EpsilonSoft')
                return result
            self.browser.evaluate("""let a=[...document.querySelectorAll('a')].filter(x=>x.href.includes('/chapter/'));
              let b=a.at(-1).parentElement.nextElementSibling.querySelectorAll('button');b[b.length-1].click()""")

            def next_page_ready():
                current = self.browser.evaluate(
                    'return [...document.querySelectorAll("a")].filter(x=>x.href.includes("/chapter/")).map(x=>x.href)'
                )
                return bool(current) and tuple(current) != previous

            poll_until(
                next_page_ready,
                10,
                'échec du chargement de la page suivante',
                stop=stop,
            )
        raise RuntimeError('limite de pagination atteinte')

    def capture(self, url, folder, limit=None, progress=None, viewport_height=None):
        """Lit les fichiers déchiffrés avant qu'ils soient dessinés sur le canevas.

        Le canevas est volontairement marqué illisible. Si aucun fichier n'est intercepté, on revient
        à la capture du canevas."""
        started = time.perf_counter()
        self.browser.arm_decoded_images()
        self.navigate(url)
        navigation = time.perf_counter() - started
        options = {'limit': limit, 'viewport_height': viewport_height or capture_height()}
        if viewport_height is not None:
            options['on_image'] = lambda image, index: save_decoded_image(folder, image, index)
            if viewport_height == DEFAULT_PREVIEW_HEIGHT:
                options['adaptive_height'] = 128000
        images = self.browser.collect_decoded_images(**options)
        if self.browser.last_collect is not None:
            self.browser.last_collect['navigation_seconds'] = round(navigation, 3)
        if images:
            return save_decoded_images(folder, images, progress)
        # Plus de pauses fixes de 6 s et 3 s : on attend que la page soit chargée et qu'un canevas existe.
        poll_until(
            lambda: self.browser.evaluate(
                "return document.readyState==='complete' && document.querySelectorAll('canvas').length>0"
            ),
            CANVAS_LOAD_TIMEOUT,
            'le lecteur EpsilonSoft ne s’est pas chargé',
            interval=0.25,
        )
        height = 2400
        self.browser.set_viewport(1280, height)
        self.browser.hide_fixed_overlays()
        nodes = wait_for_canvas_group(self.browser)
        return save_canvas_pages(self.browser, folder, nodes[:limit], height, progress)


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
