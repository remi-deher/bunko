"""Cycle de vie commun d’un navigateur Botasaurus hors écran."""

import base64
import errno
import fcntl
import hashlib
import json
import logging
import math
import os
import re
import secrets
import shlex
import shutil
import site
import socket
import subprocess
import tempfile
import threading
import time
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops

from bunko.config import DATA, env
from bunko.waiting import poll_until

log = logging.getLogger(__name__)
_startup_lock = threading.Lock()


def find_chrome() -> str:
    """Navigateur à piloter : `BUNKO_CHROME`, sinon Chromium ou Chrome présent dans le PATH."""
    configured = env('BUNKO_CHROME')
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
    flag = env('BUNKO_SOFTWARE_GL')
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
    return args + shlex.split(env('BUNKO_CHROME_ARGS') or '')


def _use_wayland_display() -> None:
    """En conteneur, Botasaurus voit `/.dockerenv` : il ajoute `--no-sandbox` et, faute de Xvfb,
    `--headless=new` (détecté par Cloudflare). Weston fournit l'écran, comme une fenêtre locale."""
    try:
        from botasaurus_driver.core import config as botasaurus_config
    except ImportError:
        return
    botasaurus_config.is_vmish = False
    botasaurus_config.is_docker = False


# Collecte des planches déchiffrées (`collect_decoded_images`) : relevé fréquent, délais de calme en secondes.
DECODE_POLL = 0.25  # secondes entre deux relevés
QUIET_BEFORE_SCROLL = 2.0  # sans nouvelle planche depuis ce délai : défiler
QUIET_AT_BOTTOM = 3.0  # en bas du document, sans nouvelle planche depuis ce délai : la collecte est finie


def capture_height() -> int | None:
    """Hauteur de fenêtre imposée pendant la capture des planches (`BUNKO_CAPTURE_HEIGHT`), sinon None."""
    raw = (env('BUNKO_CAPTURE_HEIGHT') or '').strip()
    return min(int(raw), MAX_VIEWPORT) if raw.isdigit() and int(raw) >= 600 else None


MAX_VIEWPORT = 16000  # au-delà, une seule capture n'est plus fiable : on capture par tranches

# Le lecteur déchiffre chaque planche puis appelle createImageBitmap sur le fichier obtenu.
# Le canevas est ensuite marqué comme « tainted » : toDataURL et getImageData sont refusés.
# On lit donc le blob passé à createImageBitmap, dans la page et dans le worker qui déchiffre.
_WORKER_IMAGE_HOOK = r"""
;globalThis.__bunkoWorkerHook||(globalThis.__bunkoWorkerHook=1,(()=>{
  const orig=globalThis.createImageBitmap;
  if(!orig)return;
  const channel=new BroadcastChannel('bunko-pages');
  globalThis.createImageBitmap=async function(source,...args){
    try{
      if(source instanceof Blob&&source.size>4096){
        const head=new Uint8Array(await source.slice(0,12).arrayBuffer());
        const jpeg=head[0]===255&&head[1]===216&&head[2]===255;
        const png=head[0]===137&&head[1]===80&&head[2]===78&&head[3]===71;
        const webp=head[0]===82&&head[1]===73&&head[2]===70&&head[3]===70&&head[8]===87&&head[9]===69&&head[10]===66&&head[11]===80;
        if(jpeg||png||webp){
          channel.postMessage({bytes:await source.arrayBuffer()});
        }
      }
    }catch(err){}
    return orig.call(this,source,...args);
  };
})());
"""

_DECODED_IMAGE_HOOK = r"""
if(!window.__bunkoInstalled){
  window.__bunkoInstalled=true;
  window.__bunkoBlobs=[];
  const channel=new BroadcastChannel('bunko-pages');
  channel.onmessage=(ev)=>{
    const bytes=ev.data&&ev.data.bytes;
    if(bytes)window.__bunkoBlobs.push(new Blob([bytes]));
  };
  const nativeBitmap=window.createImageBitmap.bind(window);
  async function stash(source){
    if(!(source instanceof Blob)||source.size<=4096)return;
    const head=new Uint8Array(await source.slice(0,12).arrayBuffer());
    const jpeg=head[0]===255&&head[1]===216&&head[2]===255;
    const png=head[0]===137&&head[1]===80&&head[2]===78&&head[3]===71;
    const webp=head[0]===82&&head[1]===73&&head[2]===70&&head[3]===70&&head[8]===87&&head[9]===69&&head[10]===66&&head[11]===80;
    if(!(jpeg||png||webp))return;
    window.__bunkoBlobs.push(new Blob([await source.arrayBuffer()]));
  }
  window.createImageBitmap=async function(source,...args){
    await stash(source);
    return nativeBitmap(source,...args);
  };
  const NativeBlob=window.Blob;
  const workerHook=__WORKER__;
  function PatchedBlob(parts,options){
    let next=parts;
    try{
      const type=(options&&options.type)||'';
      const list=parts?Array.from(parts):[];
      const text=list.map(part=>typeof part==='string'?part:'').join('\n');
      if(/javascript/.test(type)&&text.includes('createImageBitmap')&&!text.includes('__bunkoWorkerHook')){
        next=list.concat([workerHook]);
      }
    }catch(err){}
    return new NativeBlob(next,options);
  }
  PatchedBlob.prototype=NativeBlob.prototype;
  window.Blob=PatchedBlob;
  window.__bunkoTake=(index)=>new Promise((resolve,reject)=>{
    const blob=window.__bunkoBlobs[index];
    if(!blob)return reject(new Error('missing'));
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',')[1]);
    reader.onerror=()=>reject(reader.error);
    reader.readAsDataURL(blob);
  });
}
""".replace('__WORKER__', json.dumps(_WORKER_IMAGE_HOOK))


def unique_payloads(images):
    """Conserve l'ordre et retire les doublons exacts (le lecteur déchiffre parfois deux fois)."""
    seen = set()
    result = []
    for image in images:
        digest = hashlib.sha256(image).digest()
        if digest in seen:
            continue
        seen.add(digest)
        result.append(image)
    return result


PROFILE_LOCKS = ('SingletonLock', 'SingletonCookie', 'SingletonSocket')
# L'ancien dossier unique ne servait qu'EpsilonSoft : on le range dans son profil au premier lancement.
LEGACY_PROFILE_SOURCE = 'epsilonsoft'


def _profile_name(source_id: str) -> str:
    """Nom de dossier sûr pour l'identifiant d'une source."""
    name = re.sub(r'[^A-Za-z0-9._-]+', '-', source_id).strip('.-')
    return name or 'source'


def _park_legacy_profile(root: Path) -> None:
    """Range l'ancien profil unique (le dossier racine lui-même) dans le profil EpsilonSoft."""
    if not (root / 'Local State').is_file():
        return
    dest = root / _profile_name(LEGACY_PROFILE_SOURCE)
    if dest.exists():
        return
    try:
        migrate = open(root.parent / (root.name + '.migrate.lock'), 'a')  # noqa: SIM115
    except OSError:
        return
    try:
        fcntl.flock(migrate, fcntl.LOCK_EX)
        if not (root / 'Local State').is_file() or dest.exists():
            return
        holder = root.parent / (root.name + '.legacy')
        root.rename(holder)
        root.mkdir()
        holder.rename(dest)
    except OSError:
        return
    finally:
        migrate.close()


def writable_tree(path: Path) -> bool:
    """Vrai si l'utilisateur courant peut écrire dans le dossier et dans tout ce qu'il contient. Chrome ne démarre pas sur
    un profil qu'il ne peut pas écrire (fichiers laissés par un autre utilisateur, par exemple après un changement de
    PUID) : Botasaurus ne voit alors qu'un port de débogage qui ne s'ouvre jamais."""
    for folder, dirs, files in os.walk(path):
        if not os.access(folder, os.W_OK | os.X_OK):
            return False
        if any(not os.path.islink(p := os.path.join(folder, name)) and not os.access(p, os.W_OK) for name in files + dirs):
            return False
    return True


def _chrome_profile_busy(path: Path) -> bool:
    """Ne retire les marqueurs que si leur propriétaire local est certainement arrêté."""
    lock = path / 'SingletonLock'
    if os.path.lexists(lock):
        if not lock.is_symlink():
            return True
        try:
            host, pid = os.readlink(lock).rsplit('-', 1)
            if host != socket.gethostname() or not pid.isdigit() or int(pid) <= 0:
                return True
            try:
                os.kill(int(pid), 0)
            except ProcessLookupError:
                pass
            except OSError:
                return True
            else:
                return True
        except (OSError, ValueError):
            return True
    # Un Chrome extérieur à Bunko peut utiliser le profil sans notre verrou flock.
    endpoint = path / 'SingletonSocket'
    if os.path.lexists(endpoint):
        if not endpoint.is_symlink() and not endpoint.is_socket():
            return True
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(0.2)
            try:
                conn.connect(str(endpoint))
            except OSError as exc:
                if exc.errno not in (errno.ENOENT, errno.ECONNREFUSED):
                    return True
            else:
                return True
    return False


def acquire_profile(source_id: str | None = None):
    """(dossier, verrou) du profil Chrome persistant, ou (None, None) s'il est désactivé ou déjà utilisé.

    Chaque source a son dossier, donc son cookie `cf_clearance`. Chrome refuse deux instances sur un même
    dossier : le second navigateur de la même source prend un profil temporaire. Deux sources tournent en
    parallèle, chacune avec le sien. Sans identifiant, le dossier racine est utilisé.
    `BUNKO_BROWSER_PROFILE` change la racine, `off` désactive la persistance."""
    setting = (env('BUNKO_BROWSER_PROFILE') or '').strip()
    if setting.lower() in ('off', 'none', '0'):
        return None, None
    root = Path(setting) if setting else DATA / 'browser-profile'
    if source_id:
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None, None
        _park_legacy_profile(root)
        path = root / _profile_name(source_id)
    else:
        path = root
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
    if _chrome_profile_busy(path):
        log.warning('Profil du navigateur occupé ou état incertain (%s) : profil temporaire utilisé.', path)
        lock.close()
        return None, None
    if not writable_tree(path):
        log.warning(
            'Profil du navigateur non inscriptible (%s) : profil temporaire utilisé, le cookie Cloudflare ne sera pas gardé. '
            'Rendez ce dossier à l’utilisateur de Bunko (PUID:PGID).',
            path,
        )
        lock.close()
        return None, None
    # Le verrou Bunko et les marqueurs Chrome ont été vérifiés indépendamment.
    try:
        for name in PROFILE_LOCKS:
            (path / name).unlink(missing_ok=True)
    except OSError:
        lock.close()
        return None, None
    return path, lock


def start_with_fallback(start, profile: Path | None, release_profile):
    """Lance le navigateur avec le profil persistant ; s'il ne démarre pas (profil abîmé ou illisible : Chrome quitte avant
    d'ouvrir son port de débogage), un second essai se fait avec un profil temporaire. Sans profil persistant, l'erreur est
    levée telle quelle."""
    try:
        return start(profile)
    except Exception as first:
        if profile is None:
            raise
        log.warning('Chrome n’a pas démarré avec le profil %s (%s) : nouvel essai avec un profil temporaire.', profile, first)
        release_profile()
        try:
            return start(None)
        except Exception as second:
            raise RuntimeError(f'Chrome n’a pas démarré, même avec un profil temporaire : {second}') from second


class BrowserSession:
    def __init__(self, source_id: str | None = None):
        """`source_id` choisit le profil persistant de cette source (et son cookie)."""
        self.source_id = source_id
        if not shutil.which('weston'):
            raise RuntimeError('Weston est nécessaire pour le navigateur hors écran')
        chrome = find_chrome()
        if venv := env('MANGA_BOTA_VENV'):
            for path in (Path(venv) / 'lib').glob('python*/site-packages'):
                site.addsitedir(str(path))
        try:
            from botasaurus_driver import Driver, cdp
        except ImportError as exc:
            raise RuntimeError('Botasaurus est absent de son environnement isolé') from exc
        self.cdp, self.driver, self.weston = cdp, None, None
        self.last_collect: dict | None = None  # chiffres de la dernière collecte d'images déchiffrées
        self.profile_lock = None
        # Le pilote lit l’affichage dans l’environnement global du processus.
        with _startup_lock:
            self._start(chrome, Driver)

    def _start(self, chrome, driver_class):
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

            def weston_ready() -> bool:
                if self.weston.poll() is not None:
                    raise RuntimeError('Weston hors écran a quitté')
                return (Path(runtime) / self.socket).exists()

            poll_until(weston_ready, 10, 'Weston hors écran ne répond pas', interval=0.1)

            def start(profile_dir: Path | None):
                return driver_class(
                    profile=str(profile_dir) if profile_dir else None,
                    headless=False,
                    chrome_executable_path=chrome,
                    wait_for_complete_page_load=False,
                    arguments=chrome_arguments(),
                )

            old_wayland, old_display = os.environ.get('WAYLAND_DISPLAY'), os.environ.pop('DISPLAY', None)
            old_runtime = os.environ.get('XDG_RUNTIME_DIR')
            os.environ['XDG_RUNTIME_DIR'] = runtime
            os.environ['WAYLAND_DISPLAY'] = self.socket
            try:
                _use_wayland_display()
                profile, self.profile_lock = acquire_profile(self.source_id)
                self.driver = start_with_fallback(start, profile, self._release_profile)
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

    def _release_profile(self) -> None:
        if self.profile_lock is not None:
            self.profile_lock.close()
            self.profile_lock = None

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

    def reset_viewport(self):
        self.driver.run_cdp_command(self.cdp.emulation.clear_device_metrics_override())

    def arm_decoded_images(self):
        """À appeler avant la navigation : les prochains documents exposent les images passées à createImageBitmap.

        Botasaurus envoie `Page.enable` sans objet `params`, ce que Chrome refuse. Sans ce domaine, le script
        n'est pas rejoué sur la navigation suivante."""
        if getattr(self, '_decoded_armed', False):
            return
        from botasaurus_driver import cdp

        def enable_page():
            yield {'method': 'Page.enable', 'params': {}}

        self.driver.run_cdp_command(enable_page())
        self.driver.run_cdp_command(cdp.page.add_script_to_evaluate_on_new_document(_DECODED_IMAGE_HOOK))
        self._decoded_armed = True

    def collect_decoded_images(self, limit=None, timeout=180, viewport_height=None, on_image=None, adaptive_height=None):
        """Fait défiler le document et retourne les images déchiffrées, dans l'ordre de lecture.

        À chaque position, la collecte attend QUIET_BEFORE_SCROLL secondes sans nouvelle planche avant de défiler (les
        planches sont déchiffrées dans l'ordre du document : défiler trop tôt pourrait les mélanger), et QUIET_AT_BOTTOM en
        bas du document. `viewport_height` : hauteur de la fenêtre pendant la collecte (None : celle de l'écran) ; une
        fenêtre plus haute demande moins de pas. Les chiffres de la dernière collecte sont dans `last_collect`."""
        started = time.monotonic()
        deadline = started + timeout
        if viewport_height:
            self.set_viewport(1280, viewport_height)
        previous = None
        last_change = started
        steps = 0
        view = None
        images = []
        seen = set()
        extracted = 0
        expanded = False

        def take(count):
            nonlocal extracted
            while extracted < min(count, limit or count):
                encoded = self.evaluate(f'return window.__bunkoTake({extracted})')
                if not encoded:
                    raise RuntimeError(f'image déchiffrée {extracted + 1} illisible')
                extracted += 1
                image = base64.b64decode(encoded)
                digest = hashlib.sha256(image).digest()
                if digest not in seen:
                    seen.add(digest)
                    images.append(image)
                    if on_image:
                        on_image(image, len(images))

        while (now := time.monotonic()) < deadline:
            state = (
                self.evaluate(
                    'return {hooked:!!window.__bunkoInstalled,count:(window.__bunkoBlobs||[]).length,'
                    'top:(document.scrollingElement||document.documentElement).scrollTop,'
                    'height:(document.scrollingElement||document.documentElement).scrollHeight,view:innerHeight}'
                )
                or {}
            )
            if not state.get('hooked'):
                return []
            count = state.get('count') or 0
            take(count)
            view = state.get('view')
            at_bottom = state.get('top', 0) + state.get('view', 0) + 2 >= state.get('height', 0)
            if count != previous:
                previous, last_change = count, now
            quiet = now - last_change
            # Rester en place tant que de nouvelles planches arrivent : elles sont déchiffrées dans l'ordre du document.
            if limit and count >= limit and quiet >= QUIET_BEFORE_SCROLL:
                break
            if at_bottom:
                if quiet >= QUIET_AT_BOTTOM:
                    break
            elif quiet >= QUIET_BEFORE_SCROLL:
                if adaptive_height and not expanded and steps >= 2 and adaptive_height > (view or 0):
                    self.set_viewport(1280, adaptive_height)
                    expanded = True
                self.evaluate(
                    'const root=document.scrollingElement||document.documentElement;'
                    'root.scrollTop=Math.min(root.scrollTop+Math.round(innerHeight*0.8), root.scrollHeight)'
                )
                steps += 1
                last_change = now  # attendre de nouveau à la nouvelle position
            time.sleep(DECODE_POLL)
        else:
            raise RuntimeError('la collecte des planches a dépassé le délai imparti')
        count = self.evaluate('return (window.__bunkoBlobs||[]).length') or 0
        take(count)
        self.last_collect = {
            'pages': len(images),
            'seconds': round(time.monotonic() - started, 1),
            'steps': steps,
            'height': view,
            'expanded': expanded,
        }
        return images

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
                    # Attend que le navigateur ait peint la nouvelle position (deux images) plutôt qu'une pause fixe ;
                    # le délai de 300 ms borne l'attente si l'onglet ne reçoit plus d'images.
                    'async function(top){scrollBy(0,this.getBoundingClientRect().top+top-100);'
                    'await Promise.race([new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))),'
                    'new Promise(done=>setTimeout(done,300))]);'
                    'let r=this.getBoundingClientRect();return {x:r.x+scrollX,y:r.y+scrollY+top}}',
                    object_id=obj.object_id,
                    arguments=[call_argument(value=top)],
                    return_by_value=True,
                    await_promise=True,
                )
            )
            if error or not result.value:
                raise RuntimeError('Impossible de défiler jusqu’à la tranche à capturer')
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
            return self.evaluate('return 1') == 1  # `run_js` veut un `return` : sans lui il renvoie None, jamais 1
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
