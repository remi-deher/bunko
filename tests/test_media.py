"""Formats d'image (`bunko.media`) et valeur des couvertures enregistrées (`services.covers`)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import media
from bunko.services import covers


class Media(unittest.TestCase):
    def test_signature_decides_not_the_name(self):
        self.assertEqual(media.image_extension(b'\xff\xd8\xff\xe0' + b'0' * 20), '.jpg')
        self.assertEqual(media.image_extension(b'RIFF0000WEBPVP8 '), '.webp')
        self.assertIsNone(media.image_extension(b'<html>'))

    def test_names_and_mime_types(self):
        self.assertTrue(media.is_image_name('/wp-content/1.JPEG'))
        self.assertFalse(media.is_image_name('/page.html'))
        for name, mime in (
            ('.jpg', 'image/jpeg'),
            ('a/b.PNG', 'image/png'),
            ('webp', 'image/webp'),
            ('x.pdf', 'application/octet-stream'),
        ):
            self.assertEqual(media.mime_type(name), mime, name)
        self.assertEqual(set(media.IMG_EXT), set(media.IMAGE_TYPES))

    def test_stored_cover_values(self):
        self.assertTrue(covers.is_local('local:abc.webp'))
        self.assertFalse(covers.is_local('https://site.example/c.jpg'))
        self.assertFalse(covers.is_local(None))
        self.assertEqual(covers.public_url('local:0123456789ab-cdef.webp'), '/api/covers/0123456789ab-cdef.webp')
        self.assertIsNone(covers.public_url(''))
        self.assertEqual(covers.public_url('https://inconnu.example/c.jpg'), 'https://inconnu.example/c.jpg')  # aucune source
        self.assertTrue(covers.COVER_NAME_RE.fullmatch('0123456789ab-cdef.webp'))


if __name__ == '__main__':
    unittest.main()
