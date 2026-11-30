"""Création des livres CBZ et PDF à partir d'images."""

import io
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image, ImageOps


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
        obj(
            1,
            f'<< /Type /Catalog /Pages 2 0 R /PageLayout /{layout} /ViewerPreferences << /Direction /{direction} >>{outline} >>'.encode(),
        )
        children = ' '.join(f'{3 + i * 3} 0 R' for i in range(count))
        obj(2, f'<< /Type /Pages /Count {count} /Kids [{children}] >>'.encode())
        for i, image in enumerate(images):
            data, width, height = jpeg_data(image)
            # Taille maximale de page acceptée par de nombreux lecteurs PDF.
            scale = min(1.0, 14400 / max(width, height))
            w, h = width * scale, height * scale
            page, picture, contents = 3 + i * 3, 4 + i * 3, 5 + i * 3
            obj(
                page,
                (
                    f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w:.3f} {h:.3f}] '
                    f'/Resources << /XObject << /Im0 {picture} 0 R >> >> /Contents {contents} 0 R >>'
                ).encode(),
            )
            obj(
                picture,
                (
                    f'<< /Type /XObject /Subtype /Image /Width {width} /Height {height} '
                    f'/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(data)} >>\nstream\n'
                ).encode()
                + data
                + b'\nendstream',
            )
            commands = f'q\n{w:.3f} 0 0 {h:.3f} 0 0 cm\n/Im0 Do\nQ\n'.encode()
            obj(contents, f'<< /Length {len(commands)} >>\nstream\n'.encode() + commands + b'endstream')
        if bookmarks:
            first, last = outline_root + 1, outline_root + len(bookmarks)
            obj(outline_root, f'<< /Type /Outlines /First {first} 0 R /Last {last} 0 R /Count {len(bookmarks)} >>'.encode())
            for i, (page_index, title) in enumerate(bookmarks):
                number = first + i
                siblings = (f' /Prev {number - 1} 0 R' if i else '') + (
                    f' /Next {number + 1} 0 R' if i + 1 < len(bookmarks) else ''
                )
                encoded = (b'\xfe\xff' + title.encode('utf-16-be')).hex().upper()
                page_obj = 3 + page_index * 3
                obj(number, f'<< /Title <{encoded}> /Parent {outline_root} 0 R /Dest [{page_obj} 0 R /Fit]{siblings} >>'.encode())
        xref = out.tell()
        out.write(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
        for offset in offsets[1:]:
            out.write(f'{offset:010d} 00000 n \n'.encode())
        out.write(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
