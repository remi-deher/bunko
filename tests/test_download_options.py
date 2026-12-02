"""Options d'un téléchargement (`bunko.download.options.DownloadOptions`) : validation et ligne de commande du téléchargeur."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.contracts.enums import Format, Grouping, Lecture
from bunko.download.cli import build_parser
from bunko.download.options import DownloadOptions
from bunko.services.jobs import job_options

URL = 'https://mangas-origines.fr/oeuvre/demo/'


def parsed(opts: DownloadOptions) -> DownloadOptions:
    return DownloadOptions.from_cli(build_parser().parse_args([URL, *opts.to_argv()]))


class Options(unittest.TestCase):
    def test_text_values_become_enums_and_formats_are_listed(self):
        opts = DownloadOptions(format='les-deux', lecture='manga', grouping='ensemble')
        self.assertEqual((opts.format, opts.lecture, opts.grouping), (Format.BOTH, Lecture.MANGA, Grouping.ALL))
        self.assertEqual(opts.formats, (Format.CBZ, Format.PDF))
        self.assertEqual(DownloadOptions(format='pdf').formats, (Format.PDF,))

    def test_incoherent_options_are_refused(self):
        for bad in (
            {'grouping': 'lots'},
            {'grouping': 'lots', 'batch_size': 0},
            {'grouping': 'lots', 'batch_size': 1001},
            {'batch_size': 5},
            {'pause': -1},
            {'format': 'epub'},
        ):
            with self.assertRaises(ValueError, msg=bad):
                DownloadOptions(**bad)

    def test_command_line_round_trip(self):
        for opts in (
            DownloadOptions(),
            DownloadOptions(format='cbz', lecture='manga', grouping='lots', batch_size=12, pause=0, replace=True),
            DownloadOptions(format='pdf', grouping='ensemble', ignore_error=True, pause=1.5),
        ):
            self.assertEqual(parsed(opts), opts)
        self.assertEqual(
            DownloadOptions(format='cbz').to_argv(), ['--format', 'cbz', '--lecture', 'webtoon', '--regroupement', 'chapitre']
        )

    def test_a_stored_job_gives_its_options(self):
        row = {'format': 'cbz', 'lecture': 'manga', 'grouping': 'lots', 'size': 10, 'replace': 1}
        self.assertEqual(
            job_options(row), DownloadOptions(format='cbz', lecture='manga', grouping='lots', batch_size=10, replace=True)
        )
        # Une taille enregistrée sans regroupement « lots » est ignorée plutôt que de faire échouer la tâche.
        self.assertIsNone(job_options({**row, 'grouping': 'chapitre'}).batch_size)


if __name__ == '__main__':
    unittest.main()
