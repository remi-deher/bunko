#!/usr/bin/env python3
"""Télécharge des séries et crée des livres par chapitre ou regroupés."""
import argparse
import hashlib
import xml.etree.ElementTree as ET
from decimal import Decimal
import io
import json
import os
from pathlib import Path
import re
import sys
import time
import zipfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from rayon import sources
from rayon.download.images import atomic_target, image_extension, valid_image

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit('Pillow est nécessaire : installez le paquet python-pillow.')

DEFAULT_SERIES = 'https://mangas-origines.fr/oeuvre/overgeared/'
HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; ImageChapterDownloader/1.0)', 'Accept': '*/*'}

def fetch(url, referer=None, retries=3):
    headers = dict(HEADERS)
    if referer:
        headers['Referer'] = referer
    for attempt in range(retries):
        try:
            with urlopen(Request(url, headers=headers), timeout=40) as response:
                return response.read(), response.headers.get_content_type()
        except HTTPError as exc:
            if exc.code == 403:
                raise RuntimeError('accès refusé (HTTP 403), éventuellement par Cloudflare ; ouvrir le site dans un navigateur pour vérifier son accessibilité') from exc
            if exc.code == 404:
                raise RuntimeError('page ou image introuvable (HTTP 404)') from exc
            if exc.code != 429 and exc.code < 500:
                raise RuntimeError(f'erreur HTTP {exc.code}') from exc
            error = exc
        except (URLError, TimeoutError, OSError) as exc:
            error = exc
        if attempt + 1 < retries:
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f'échec après {retries} tentatives : {error}')

def make_cbz(target, images, mode='webtoon', bookmarks=None):
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for index, path in enumerate(images, 1):
            # Les noms sont numérotés pour rester dans l'ordre dans les lecteurs CBZ.
            archive.write(path, f'{index:04d}{path.suffix.lower()}')
        manga = 'YesAndRightToLeft' if mode == 'manga' else 'No'
        info = ET.Element('ComicInfo')
        ET.SubElement(info, 'Manga').text = manga
        ET.SubElement(info, 'PageCount').text = str(len(images))
        if bookmarks:
            pages = ET.SubElement(info, 'Pages')
            for index, title in bookmarks:
                ET.SubElement(pages, 'Page', Image=str(index), Bookmark=title)
        archive.writestr('ComicInfo.xml', ET.tostring(info, encoding='utf-8', xml_declaration=True))

def jpeg_data(path):
    with Image.open(path) as source:
        source = ImageOps.exif_transpose(source)
        if source.mode != 'RGB':
            if 'A' in source.getbands():
                rgba = source.convert('RGBA')
                background = Image.new('RGB', rgba.size, 'white')
                background.paste(rgba, mask=rgba.getchannel('A'))
                source = background
            else:
                source = source.convert('RGB')
        width, height = source.size
        data = io.BytesIO()
        source.save(data, format='JPEG', quality=95, subsampling=0)
        return data.getvalue(), width, height

def make_pdf(target, images, mode='webtoon', bookmarks=None):
    # Un flux par image : ne conserve jamais toutes les pages en mémoire.
    count = len(images)
    bookmarks = bookmarks or []
    outline_root = 3 + 3 * count
    offsets = [0] * (3 + 3 * count + (1 + len(bookmarks) if bookmarks else 0))
    with open(target, 'wb') as out:
        out.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
        def obj(number, body):
            offsets[number] = out.tell()
            out.write(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
        layout = 'SinglePage' if mode == 'manga' else 'OneColumn'
        direction = 'R2L' if mode == 'manga' else 'L2R'
        outline = f' /Outlines {outline_root} 0 R /PageMode /UseOutlines' if bookmarks else ''
        obj(1, f'<< /Type /Catalog /Pages 2 0 R /PageLayout /{layout} /ViewerPreferences << /Direction /{direction} >>{outline} >>'.encode())
        children = ' '.join(f'{3 + i * 3} 0 R' for i in range(count))
        obj(2, f'<< /Type /Pages /Count {count} /Kids [{children}] >>'.encode())
        for i, image in enumerate(images):
            data, width, height = jpeg_data(image)
            # Taille maximale de page acceptée par de nombreux lecteurs PDF.
            scale = min(1.0, 14400 / max(width, height))
            w, h = width * scale, height * scale
            page, picture, contents = 3 + i * 3, 4 + i * 3, 5 + i * 3
            obj(page, (f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w:.3f} {h:.3f}] '
                       f'/Resources << /XObject << /Im0 {picture} 0 R >> >> /Contents {contents} 0 R >>').encode())
            obj(picture, (f'<< /Type /XObject /Subtype /Image /Width {width} /Height {height} '
                          f'/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(data)} >>\nstream\n').encode()
                + data + b'\nendstream')
            commands = f'q\n{w:.3f} 0 0 {h:.3f} 0 0 cm\n/Im0 Do\nQ\n'.encode()
            obj(contents, f'<< /Length {len(commands)} >>\nstream\n'.encode() + commands + b'endstream')
        if bookmarks:
            first, last = outline_root + 1, outline_root + len(bookmarks)
            obj(outline_root, f'<< /Type /Outlines /First {first} 0 R /Last {last} 0 R /Count {len(bookmarks)} >>'.encode())
            for i, (page_index, title) in enumerate(bookmarks):
                number = first + i
                siblings = (f' /Prev {number-1} 0 R' if i else '') + (f' /Next {number+1} 0 R' if i+1 < len(bookmarks) else '')
                encoded = (b'\xfe\xff' + title.encode('utf-16-be')).hex().upper()
                page_obj = 3 + page_index * 3
                obj(number, f'<< /Title <{encoded}> /Parent {outline_root} 0 R /Dest [{page_obj} 0 R /Fit]{siblings} >>'.encode())
        xref = out.tell()
        out.write(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
        for offset in offsets[1:]:
            out.write(f'{offset:010d} 00000 n \n'.encode())
        out.write(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())

def download_chapter(label, page, source, pause, ignore_error=False):
    """Télécharge un chapitre avec la source qui possède cette adresse ; renvoie (images, nombre ignoré)."""
    print(f'{label} : lecture de {page}', flush=True)
    owner = sources.for_url(page)
    if owner is None:
        raise RuntimeError(f'aucune source ne gère cette adresse : {page}')
    return owner.download_chapter(label, page, source, pause, ignore_error)

def download_http_chapter(owner, label, page, source, pause, ignore_error=False):
    """Téléchargement générique des sources HTTP : la source fournit les adresses d'images de la page."""
    content, content_type = fetch(page)
    time.sleep(pause)
    if content_type not in ('text/html', 'application/xhtml+xml'):
        raise RuntimeError(f'la page reçue ne semble pas être du HTML ({content_type})')
    image_urls = owner.chapter_image_urls(page, content)
    if not image_urls:
        raise RuntimeError('aucune image trouvée : structure du site différente ou accès bloqué')
    folder = source / label
    folder.mkdir(parents=True, exist_ok=True)
    images = []
    for index, url in enumerate(image_urls, 1):
        prefix = f'{index:03d}'
        existing = [folder / (prefix + ext) for ext in ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif')]
        available = next((p for p in existing if p.is_file() and valid_image(p)), None)
        if available:
            print(f'  {prefix}/{len(image_urls):03d} : déjà présente', flush=True)
            images.append(available)
            continue
        try:
            data, _ = fetch(url, referer=page)
            time.sleep(pause)
            extension = image_extension(data)
            if not extension:
                raise RuntimeError(f'la page {index} ne contient pas une image reconnue : {url}')
            target = folder / (prefix + extension)
            def write_image(temp):
                temp.write_bytes(data)
                if not valid_image(temp):
                    raise RuntimeError(f'image {index} endommagée ou format non pris en charge')
            atomic_target(target, write_image)
        except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
            if not ignore_error or 'HTTP 403' in str(exc):
                raise
            print(f'  Attention : image source {index} ignorée ({url}) : {exc}', file=sys.stderr, flush=True)
            continue
        images.append(target)
        print(f'  {prefix}/{len(image_urls):03d} : enregistrée', flush=True)
    if not images:
        raise RuntimeError('aucune image valide : aucun livre ne sera créé')
    if len(images) != len(image_urls):
        print(f'  Attention : chapitre incomplet, {len(image_urls) - len(images)} image(s) ignorée(s) sur {len(image_urls)}.', file=sys.stderr, flush=True)
    return images, len(image_urls) - len(images)

def series_url_and_slug(value):
    parsed = urlparse(value)
    try:
        invalid = parsed.scheme not in ('http', 'https') or parsed.query or parsed.fragment or parsed.username or parsed.password or parsed.port
    except ValueError:
        invalid = True
    if invalid:
        raise ValueError('URL de série invalide')
    found = sources.parse_series_url(parsed)
    if found:
        return found
    raise ValueError('indiquez une URL de série ' + sources.url_hint())

def chapter_label(number):
    whole, dot, fraction = format(number, 'f').partition('.')
    return f'chapitre-{int(whole):03d}' + (f'-{fraction}' if dot else '')

LIBRARY_PATH = Path(os.environ.get('MANGA_LEGACY_LIBRARY', str(Path.home() / '.local/share/mangas-origines/bibliotheque.json')))

def load_library():
    if not LIBRARY_PATH.exists():
        return {}
    with LIBRARY_PATH.open(encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError('bibliothèque invalide : dictionnaire attendu')
    return data

def save_library(library):
    def write(temp):
        temp.write_text(json.dumps(library, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    atomic_target(LIBRARY_PATH, write)

def parse_selection(selection, available):
    chosen = set()
    for token in selection.split(','):
        token = token.strip()
        match = re.fullmatch(r'(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?', token)
        if not match:
            raise ValueError(f'sélection invalide : {token!r} ; exemple : 1-10, 12, 14.5')
        start = Decimal(match.group(1))
        end = Decimal(match.group(2)) if match.group(2) else start
        if end < start:
            raise ValueError(f'plage inversée : {token}')
        if start == end and start not in available:
            raise ValueError(f'chapitre {start} introuvable')
        matches = {n for n in available if start <= n <= end}
        if not matches:
            raise ValueError(f'aucun chapitre disponible dans {token}')
        chosen.update(matches)
    return sorted(chosen)

def discover(series_url, pause=0, progress=None):
    owner = sources.for_url(series_url)
    if owner is None:
        raise RuntimeError(f'aucune source ne gère cette adresse : {series_url}')
    return owner.discover(series_url, pause, progress)

def grouped_name(group):
    # Le condensat distingue les sélections discontinues avec les mêmes bornes.
    identifiers = ','.join(map(str, group))
    digest = hashlib.sha256(identifiers.encode()).hexdigest()[:10]
    first = chapter_label(group[0]).removeprefix('chapitre-')
    last = chapter_label(group[-1]).removeprefix('chapitre-')
    return f'livre-chapitres-{first}-a-{last}-{digest}'

def run_grouped(args, chapters, found, source, destination, slug, series_url, library):
    size = args.taille_lot if args.regroupement == 'lots' else len(chapters)
    groups = [chapters[i:i+size] for i in range(0, len(chapters), size)]
    entry = library.setdefault(slug, {'url': series_url, 'completed': {}})
    entry.update({'url': series_url, 'lecture': args.lecture, 'format': args.format, 'source': str(source), 'destination': str(destination)})
    entry.setdefault('completed', {})
    books = entry.setdefault('books', {})
    created, incomplete, kept, failures = [], [], [], []
    for group in groups:
        name = grouped_name(group)
        print(f'\nLivre {name} : chapitres ' + ', '.join(map(str, group)), flush=True)
        images, bookmarks = [], []
        skipped_total = 0
        try:
            for chapter in group:
                chapter_images, skipped = download_chapter(chapter_label(chapter), found[chapter], source, args.pause, args.ignore_error)
                bookmarks.append((len(images), f'Chapitre {chapter}'))
                images.extend(chapter_images)
                skipped_total += skipped
            produced = []
            for fmt, writer in (('cbz', make_cbz), ('pdf', make_pdf)):
                if args.format not in (fmt, 'les-deux'):
                    continue
                target = destination / f'{name}.{fmt}'
                if target.exists() and not args.remplacer:
                    print(f'  {target.name} : existe déjà, conservé', flush=True)
                    kept.append(target.name)
                    continue
                print(f'  {target.name} : création ({len(images)} pages)...', flush=True)
                atomic_target(target, lambda temp: writer(temp, images, args.lecture, bookmarks))
                produced.append(fmt)
                created.append(target.name)
            if skipped_total:
                incomplete.append(f'{name} ({skipped_total} image(s) manquante(s))')
                # Un fichier remplacé par une version incomplète ne doit plus
                # être considéré comme complet dans la bibliothèque.
                previous = books.get(name)
                if previous and produced:
                    remaining = [fmt for fmt in previous.get('formats', []) if fmt not in produced]
                    if remaining:
                        previous['formats'] = remaining
                    else:
                        books.pop(name, None)
            elif produced:
                previous = books.get(name, {})
                if previous.get('lecture') == args.lecture and previous.get('destination') == str(destination):
                    produced = sorted(set(produced) | set(previous.get('formats', [])))
                books[name] = {'chapters': list(map(str, group)), 'formats': produced, 'lecture': args.lecture, 'destination': str(destination)}
            save_library(library)
        except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
            print(f'  Erreur {name} : {exc}', file=sys.stderr, flush=True)
            failures.append(f'{name} : {exc}')
            if 'HTTP 403' in str(exc):
                break
    print('\nBilan :')
    for title, values in (('Livres créés', created), ('Livres incomplets', incomplete), ('Livres existants conservés', kept), ('En erreur', failures)):
        print(f'  {title} : ' + (', '.join(values) if values else 'aucun'))
    print(f'  Livres : {destination}')
    return 1 if failures or incomplete else 0

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serie', nargs='?', default=DEFAULT_SERIES, help='URL de la série (défaut : Overgeared)')
    parser.add_argument('--debut', type=int, help='premier chapitre inclus')
    parser.add_argument('--fin', type=int, help='dernier chapitre inclus')
    parser.add_argument('--chapitres', type=int, nargs='+', help='liste de chapitres précis, par exemple : 77 105 111')
    parser.add_argument('--selection', help='chapitres et plages, par exemple : 1-10,12,14.5')
    parser.add_argument('--dossier', type=Path, help='dossier des images (par défaut, propre à la série)')
    parser.add_argument('--destination', type=Path, help='dossier des livres (par défaut, propre à la série)')
    parser.add_argument('--format', choices=('cbz', 'pdf', 'les-deux'), default='les-deux', help='formats à créer (défaut : les-deux)')
    parser.add_argument('--regroupement', choices=('chapitre', 'ensemble', 'lots'), default='chapitre', help='un fichier par chapitre, un seul livre, ou des livres par lots')
    parser.add_argument('--taille-lot', type=int, help='nombre de chapitres par livre avec --regroupement lots')
    parser.add_argument('--lecture', choices=('webtoon', 'manga'), default='webtoon', help='webtoon : défilement vertical ; manga : pages, sens droite vers gauche (défaut : webtoon)')
    parser.add_argument('--pause', type=float, default=0.5, help='secondes entre les requêtes réussies (défaut : 0,5)')
    parser.add_argument('--remplacer', action='store_true', help='recréer les livres existants')
    parser.add_argument('--ignore-error', action='store_true', help='ignorer les images en erreur et créer un livre incomplet avec les pages restantes')
    args = parser.parse_args(argv)
    if args.regroupement == 'lots' and (args.taille_lot is None or args.taille_lot < 1):
        parser.error('--regroupement lots nécessite --taille-lot supérieur à zéro')
    if args.regroupement != 'lots' and args.taille_lot is not None:
        parser.error('--taille-lot nécessite --regroupement lots')
    try:
        series_url, slug = series_url_and_slug(args.serie)
    except ValueError as exc:
        parser.error(str(exc))
    if sum((args.chapitres is not None, args.selection is not None, args.debut is not None or args.fin is not None)) > 1:
        parser.error('--chapitres, --selection et --debut/--fin sont exclusifs')
    if (args.debut is not None and args.debut < 0 or args.fin is not None and args.fin < 0
            or args.debut is not None and args.fin is not None and args.fin < args.debut
            or args.pause < 0 or args.chapitres and any(n < 0 for n in args.chapitres)):
        parser.error('la plage doit être positive et ordonnée ; la pause doit être positive ou nulle')
    owner = sources.for_slug(slug)
    source = args.dossier or owner.images_dir(slug)
    destination = args.destination or owner.books_dir(slug)
    print(f'Série : {series_url}', flush=True)
    try:
        found = discover(series_url, args.pause)
        library = load_library()
    except (RuntimeError, OSError, ValueError) as exc:
        print(f'Erreur lors de la découverte ou de la lecture de la bibliothèque : {exc}', file=sys.stderr)
        return 1
    print(f'{len(found)} chapitre(s) trouvé(s) sur le site.', flush=True)
    if args.selection is not None:
        try:
            chapters = parse_selection(args.selection, found)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    elif args.chapitres is not None:
        requested = list(dict.fromkeys(map(Decimal, args.chapitres)))
        missing = [number for number in requested if number not in found]
        if missing:
            print('Chapitres demandés introuvables : ' + ', '.join(map(str, missing)), file=sys.stderr)
            return 1
        chapters = requested
    else:
        chapters = [n for n in sorted(found) if (args.debut is None or n >= args.debut) and (args.fin is None or n <= args.fin)]
    if not chapters:
        print('Aucun chapitre trouvé dans la plage demandée.', file=sys.stderr)
        return 1
    print(f'Images : {source}\nLivres : {destination}\nLecture : {args.lecture}', flush=True)
    if args.regroupement != 'chapitre':
        return run_grouped(args, sorted(chapters), found, source, destination, slug, series_url, library)
    failures, successes, incomplete, preserved = [], [], [], []
    entry = library.setdefault(slug, {'url': series_url, 'completed': {}})
    entry.update({'url': series_url, 'lecture': args.lecture, 'format': args.format, 'source': str(source), 'destination': str(destination)})
    entry.setdefault('completed', {})
    for chapter in chapters:
        label = chapter_label(chapter)
        try:
            images, skipped = download_chapter(label, found[chapter], source, args.pause, args.ignore_error)
            kept = False
            produced = []
            for fmt, writer in (('cbz', make_cbz), ('pdf', make_pdf)):
                if args.format not in (fmt, 'les-deux'):
                    continue
                target = destination / f'{label}.{fmt}'
                if target.exists() and not args.remplacer:
                    print(f'  {target.name} : existe déjà, conservé (utilisez --remplacer pour le recréer)', flush=True)
                    kept = True
                    continue
                print(f'  {target.name} : création ({len(images)} images)...', flush=True)
                atomic_target(target, lambda temp: writer(temp, images, args.lecture))
                print(f'  {target.name} : créé.', flush=True)
                produced.append(fmt)
            if skipped:
                incomplete.append(str(chapter))
            else:
                (preserved if kept else successes).append(str(chapter))
                previous = entry['completed'].get(str(chapter), {})
                if previous.get('lecture') == args.lecture and previous.get('destination') == str(destination):
                    produced = sorted(set(produced) | set(previous.get('formats', [])))
                if produced:
                    entry['completed'][str(chapter)] = {'formats': produced, 'lecture': args.lecture, 'destination': str(destination)}
            save_library(library)
        except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
            print(f'  Erreur {label} : {exc}', file=sys.stderr, flush=True)
            failures.append(str(chapter))
            if 'HTTP 403' in str(exc):
                break
    print('\nBilan :')
    for title, values in (('Créés', successes), ('Incomplets', incomplete), ('Livres existants conservés', preserved), ('En erreur', failures)):
        print(f'  {title} : ' + (', '.join(values) if values else 'aucun'))
    attempted = len(successes) + len(incomplete) + len(preserved) + len(failures)
    if attempted < len(chapters):
        print(f'  Non traités : {len(chapters) - attempted}')
    print(f'  Livres : {destination}')
    return 1 if failures or incomplete else 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('\nInterrompu ; relancez la même commande pour reprendre.', file=sys.stderr)
        sys.exit(130)
