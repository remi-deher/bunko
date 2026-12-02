import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko.services import reader
from bunko.errors import NotFoundError


class TestImagePageCache(unittest.TestCase):
    def setUp(self):
        reader._sorted_images.cache_clear()
        self.addCleanup(reader._sorted_images.cache_clear)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.chapter = self.root / '1'
        self.chapter.mkdir()
        for name in ('10.png', '2.png', '1.png'):
            (self.chapter / name).write_bytes(b'x')
        patcher = patch.object(reader, 'images_dir', return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(reader, 'chapter_label', return_value='1')
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self, i):
        return reader.image_page('url', '1', i).name

    def test_pages_come_in_natural_order(self):
        self.assertEqual([self.page(i) for i in range(3)], ['1.png', '2.png', '10.png'])

    def test_the_folder_is_listed_once_for_consecutive_pages(self):
        with patch.object(Path, 'iterdir', autospec=True, side_effect=Path.iterdir) as listing:
            for i in range(3):
                self.page(i)
            self.assertEqual(listing.call_count, 1)

    def test_a_new_file_invalidates_the_cache(self):
        self.assertEqual(self.page(2), '10.png')
        (self.chapter / '3.png').write_bytes(b'x')
        stat = self.chapter.stat()
        os.utime(self.chapter, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))  # horloge grossière du système de fichiers
        self.assertEqual([self.page(i) for i in range(4)], ['1.png', '2.png', '3.png', '10.png'])

    def test_missing_folder_and_out_of_range_pages_are_not_found(self):
        with self.assertRaises(NotFoundError):
            self.page(3)
        with self.assertRaises(NotFoundError):
            self.page(-1)
        with patch.object(reader, 'chapter_label', return_value='absent'), self.assertRaises(NotFoundError):
            self.page(0)


if __name__ == '__main__':
    unittest.main()
