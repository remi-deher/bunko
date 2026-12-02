import io
from pathlib import Path
import sys
import tempfile
import unittest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko.download.images import atomic_target, valid_image
from bunko.media import image_extension


class TestImageFiles(unittest.TestCase):
    def test_atomic_failure_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'page.png'
            target.write_bytes(b'ancien')

            def failing(temp):
                temp.write_bytes(b'nouveau')
                raise ValueError('échec simulé')

            with self.assertRaises(ValueError):
                atomic_target(target, failing)
            self.assertEqual(target.read_bytes(), b'ancien')
            self.assertEqual(list(Path(folder).iterdir()), [target])

    def test_image_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'page.png'
            buf = io.BytesIO()
            Image.new('RGB', (5, 8), 'white').save(buf, 'PNG')
            atomic_target(target, lambda path: path.write_bytes(buf.getvalue()))
            self.assertTrue(valid_image(target))
            self.assertEqual(image_extension(target.read_bytes()), '.png')
            target.write_bytes(b'ceci ne contient pas une image')
            self.assertFalse(valid_image(target))


if __name__ == '__main__':
    unittest.main()
