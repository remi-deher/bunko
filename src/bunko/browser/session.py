"""Cycle de vie commun d’un navigateur Botasaurus hors écran."""

import base64
import fcntl
import math
import os
import secrets
import shlex
import shutil
import site
import subprocess
import tempfile
import time
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops

from bunko.config import DATA


def find_chrome() -> str:
    """Navigateur à piloter : `BUNKO_CHROME`, sinon Chromium ou Chrome présent dans le PATH."""
    configured = os.environ.get('BUNKO_CHROME')
    if configured:
        return configured
    for name in ('chromium', 'google-chrome-stable', 'google-chrome', 'chromium-browser'):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError('Aucun navigateur (Chromium ou Chrome) n’est installé ; utilisez l’image complète de Bunko')


SOFTWARE_GL_ARGS = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']


def use_software_gl() -> bool:
    """WebGL logiciel : forcé par `BUNKO_SOFTWARE_GL=1`, désactivé par `0`, sinon seulement sans `/dev/dri`."""
    flag = os.environ.get('BUNKO_SOFTWARE_GL')
    if flag == '1':
        return True
    if flag == '0':
        return False
    return not Path('/dev/dri').is_dir()


def chrome_arguments() -> list[str]:
    """Arguments de Chrome. Sans GPU, WebGL est émulé par SwiftShader : sans lui EpsilonSoft refuse
    de charger ses résultats. `BUNKO_CHROME_ARGS` ajoute des arguments libres."""
    args = ['--ozone-platform=wayland']
    if use_software_gl():
        args += SOFTWARE_GL_ARGS
    return args + shlex.split(os.environ.get('BUNKO_CHROME_ARGS', ''))


def _use_wayland_display() -> None:
    """En conteneur, Botasaurus voit `/.dockerenv` : il ajoute `--no-sandbox` et, faute de Xvfb,
    `--headless=new` (détecté par Cloudflare). Weston fournit l'écran, comme une fenêtre locale."""
    try:
        from botasaurus_driver.core import config as botasaurus_config
    except ImportError:
        return
    botasaurus_config.is_vmish = False
    botasaurus_config.is_docker = False


MAX_VIEWPORT = 16000  # au-delà, une seule capture n'est plus fiable : on capture par tranches
PROFILE_LOCKS = ('SingletonLock', 'SingletonCookie', 'SingletonSocket')


def acquire_profile():
    """(dossier, verrou) du profil Chrome persistant, ou (None, None) s'il est désactivé ou déjà utilisé.

    Le profil garde le cookie `cf_clearance` : Cloudflare ne repose pas son défi à chaque lancement. Chrome refuse
    deux instances sur un même profil ; le premier processus prend le verrou, les suivants utilisent un profil
    temporaire. `BUNKO_BROWSER_PROFILE` change le dossier, `off` désactive la persistance."""
    setting = os.environ.get('BUNKO_BROWSER_PROFILE', '').strip()
    if setting.lower() in ('off', 'none', '0'):
        return None, None
    path = Path(setting) if setting else DATA / 'browser-profile'
    try:
        path.mkdir(parents=True, exist_ok=True)
        lock = open(path.parent / (path.name + '.lock'), 'a')  # noqa: SIM115 - gardé ouvert pendant la session
    except OSError:
        return None, None
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None, None
    # Le verrou est à nous : les marqueurs de Chrome qui restent viennent d'un arrêt brutal (conteneur tué).
    for name in PROFILE_LOCKS:
        (path / name).unlink(missing_ok=True)
    return path, lock


class BrowserSession:
    def __init__(self):
        if not shutil.which('weston'):
            raise RuntimeError('Weston est nécessaire pour le navigateur hors écran')
        chrome = find_chrome()
        if venv := os.environ.get('MANGA_BOTA_VENV'):
            for path in (Path(venv) / 'lib').glob('python*/site-packages'):
                site.addsitedir(str(path))
        try:
            from botasaurus_driver import Driver, cdp
        except ImportError as exc:
            raise RuntimeError('Botasaurus est absent de son environnement isolé') from exc
        self.cdp, self.driver, self.weston = cdp, None, None
        self.profile_lock = None
        runtime = os.environ.get('XDG_RUNTIME_DIR')
        self.runtime_dir = None
        if not runtime:
            self.runtime_dir = tempfile.TemporaryDirectory(prefix='bunko-runtime-')
            runtime = self.runtime_dir.name
        self.socket = 'bunko-browser-' + secrets.token_hex(6)
        self.log = tempfile.TemporaryFile()
        try:
            self.weston = subprocess.Popen(
                [
                    'weston',
                    '--backend=headless-backend.so',
                    '--socket=' + self.socket,
                    '--idle-time=0',
                    '--width=1280',
                    '--height=2400',
                    '--no-config',
                ],
                stdout=self.log,
                stderr=self.log,
                env={**os.environ, 'XDG_RUNTIME_DIR': runtime},
            )
            for _ in range(100):
                if self.weston.poll() is not None:
                    raise RuntimeError('Weston hors écran a quitté')
                if (Path(runtime) / self.socket).exists():
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError('Weston hors écran ne répond pas')
            old_wayland, old_display = os.environ.get('WAYLAND_DISPLAY'), os.environ.pop('DISPLAY', None)
            old_runtime = os.environ.get('XDG_RUNTIME_DIR')
            os.environ['XDG_RUNTIME_DIR'] = runtime
            os.environ['WAYLAND_DISPLAY'] = self.socket
            _use_wayland_display()
            profile, self.profile_lock = acquire_profile()
            try:
                self.driver = Driver(
                    profile=str(profile) if profile else None,
                    headless=False,
                    chrome_executable_path=chrome,
                    wait_for_complete_page_load=False,
                    arguments=chrome_arguments(),
                )
            finally:
                if old_wayland is None:
                    os.environ.pop('WAYLAND_DISPLAY', None)
                else:
                    os.environ['WAYLAND_DISPLAY'] = old_wayland
                if old_display is not None:
                    os.environ['DISPLAY'] = old_display
                if old_runtime is None:
                    os.environ.pop('XDG_RUNTIME_DIR', None)
                else:
                    os.environ['XDG_RUNTIME_DIR'] = old_runtime
        except Exception:
            self.close()
            raise

    def navigate(self, url, timeout=60, *, cloudflare=False):
        """Ouvre une URL avec le pilote configuré pour cette session."""
        if cloudflare:
            self.driver.google_get(url, bypass_cloudflare=cloudflare, timeout=timeout)
        else:
            self.driver.get(url, timeout=timeout)

    def evaluate(self, script):
        return self.driver.run_js(script)

    def set_viewport(self, width, height):
        self.driver.run_cdp_command(
            self.cdp.emulation.set_device_metrics_override(width=width, height=height, device_scale_factor=1, mobile=False)
        )

    def hide_fixed_overlays(self):
        self.evaluate(
            "document.querySelectorAll('*').forEach(e=>{if(['fixed','sticky'].includes(getComputedStyle(e).position))e.style.setProperty('visibility','hidden','important')})"
        )

    def closed_canvas_groups(self):
        """Retourne les groupes de canevas dans les composants fermés, dans l'ordre du DOM."""
        groups = []

        def walk(node, group=None):
            if node.node_name == 'CANVAS' and group is not None:
                group.append(node)
            for child in node.children or []:
                walk(child, group)
            for shadow in node.shadow_roots or []:
                sub = [] if 'CLOSED' in str(shadow.shadow_root_type) else group
                if sub is not group:
                    groups.append(sub)
                walk(shadow, sub)
            if node.content_document:
                walk(node.content_document, group)

        root = self.driver.run_cdp_command(self.cdp.dom.get_document(depth=-1, pierce=True))
        walk(root)
        return [group for group in groups if group]

    def _capture_tiles(self, obj, size, viewport_height):
        """Capture un canevas plus haut que la fenêtre : une tranche à la fois, assemblées en un PNG."""
        width, height = round(size['w']), round(size['h'])
        step = max(500, viewport_height - 400)
        call_argument = self.cdp.runtime.CallArgument
        page = Image.new('RGB', (width, height))
        for top in range(0, height, step):
            part = min(step, height - top)
            result, error = self.driver.run_cdp_command(
                self.cdp.runtime.call_function_on(
                    'function(top){scrollBy(0,this.getBoundingClientRect().top+top-100);'
                    'let r=this.getBoundingClientRect();return {x:r.x+scrollX,y:r.y+scrollY+top}}',
                    object_id=obj.object_id,
                    arguments=[call_argument(value=top)],
                    return_by_value=True,
                )
            )
            if error or not result.value:
                raise RuntimeError('Impossible de défiler jusqu’à la tranche à capturer')
            time.sleep(0.3)
            clip = self.cdp.page.Viewport(x=result.value['x'], y=result.value['y'], width=width, height=part, scale=1)
            raw = base64.b64decode(
                self.driver.run_cdp_command(
                    self.cdp.page.capture_screenshot(format_='png', clip=clip, from_surface=True, capture_beyond_viewport=False)
                )
            )
            with Image.open(BytesIO(raw)).convert('RGB') as tile:
                if tile.size != (width, part):
                    tile = tile.resize((width, part))
                page.paste(tile, (0, top))
        out = BytesIO()
        page.save(out, format='PNG')
        return out.getvalue()

    def capture_stable_canvas(self, node, viewport_height=2400, timeout=60):
        """Capture un canevas après chargement et stabilisation ; échoue si douteux."""
        obj = self.driver.run_cdp_command(self.cdp.dom.resolve_node(backend_node_id=node.backend_node_id))

        def scroll():
            self.driver.run_cdp_command(
                self.cdp.runtime.call_function_on(
                    'function(){this.parentElement.scrollIntoView({block:"center",behavior:"instant"})}', object_id=obj.object_id
                )
            )

        scroll()
        last = None
        stable = 0
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            time.sleep(0.8)
            result, error = self.driver.run_cdp_command(
                self.cdp.runtime.call_function_on(
                    'function(){let r=this.getBoundingClientRect();return {x:r.x+scrollX,y:r.y+scrollY,w:r.width,h:r.height,iw:this.width,ih:this.height,top:r.top,bottom:r.bottom,view:innerHeight}}',
                    object_id=obj.object_id,
                    return_by_value=True,
                )
            )
            if error:
                raise RuntimeError('Impossible de mesurer la page à capturer')
            v = result.value or {}
            if min(v.get('iw', 0), v.get('ih', 0), v.get('w', 0), v.get('h', 0)) <= 0:
                scroll()
                last = None
                stable = 0
                continue
            tall = v['h'] + 200 > viewport_height
            if tall and math.ceil(v['h'] + 300) <= MAX_VIEWPORT:
                viewport_height = math.ceil(v['h'] + 300)
                self.set_viewport(1280, viewport_height)
                scroll()
                last = None
                stable = 0
                continue
            if not tall and (v['top'] < -1 or v['bottom'] > v['view'] + 1):
                scroll()
                last = None
                stable = 0
                continue
            if tall:  # Trop haute pour une fenêtre (limite du navigateur) : capture par tranches.
                raw = self._capture_tiles(obj, v, viewport_height)
            else:
                clip = self.cdp.page.Viewport(x=v['x'], y=v['y'], width=v['w'], height=v['h'], scale=1)
                raw = base64.b64decode(
                    self.driver.run_cdp_command(
                        self.cdp.page.capture_screenshot(
                            format_='png', clip=clip, from_surface=True, capture_beyond_viewport=False
                        )
                    )
                )
            with Image.open(BytesIO(raw)).convert('RGB') as image:
                points = [
                    image.getpixel((int(image.width * x), int(image.height * y)))
                    for x in (0.25, 0.5, 0.75)
                    for y in (0.2, 0.5, 0.8)
                ]
                blank = all(max(c) - min(c) < 3 and 25 <= sum(c) / 3 <= 40 for c in points)
                same = last is not None and image.size == last.size and ImageChops.difference(image, last).getbbox() is None
                last = image.copy()
            stable = stable + 1 if same and not blank else 0
            if stable >= 2:
                return raw, viewport_height
        raise RuntimeError('Page vide ou instable ; aucun livre incomplet créé')

    def is_alive(self) -> bool:
        """Vérifie que l'affichage Weston et le pilote du navigateur répondent toujours."""
        if self.driver is None or self.weston is None or self.weston.poll() is not None:
            return False
        try:
            return self.evaluate('1') == 1
        except Exception:
            return False

    def close(self):
        if self.driver:
            try:
                self.driver.close()
            except Exception:
                pass
            self.driver = None
        if getattr(self, 'profile_lock', None):
            self.profile_lock.close()  # libère le verrou du profil
            self.profile_lock = None
        if self.weston and self.weston.poll() is None:
            self.weston.terminate()
            try:
                self.weston.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.weston.kill()
                self.weston.wait()
        if getattr(self, 'log', None) and not self.log.closed:
            self.log.close()
        if self.runtime_dir is not None:
            self.runtime_dir.cleanup()
            self.runtime_dir = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
