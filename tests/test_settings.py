"""Registre des réglages (`contracts.settings`) et leur lecture/écriture typée (`services.settings`)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import db
from bunko.contracts import ReaderPrefsIn
from bunko.contracts.limits import FOLLOW_INTERVAL_HOURS, FOLLOW_MAX_CHAPTERS
from bunko.contracts.settings import ALLOWED_SETTINGS, REGISTRY, parse_quiet
from bunko.errors import InvalidInputError
from bunko.services import settings, state


class Registry(unittest.TestCase):
    def test_every_setting_has_a_valid_default(self):
        for key, setting in REGISTRY.items():
            self.assertTrue(setting.accepts(setting.dump(setting.default)), key)

    def test_interface_settings_are_the_exported_choices(self):
        self.assertEqual(
            list(ALLOWED_SETTINGS),
            [
                'theme',
                'sort',
                'mode',
                'layout',
                'direction',
                'fit',
                'cover',
                'autohide',
                'view',
                'library',
                'preview_height',
                'disabled_sources',
            ],
        )
        self.assertFalse(any(k.startswith('follow_') for k in ALLOWED_SETTINGS))

    def test_conversion_text_and_typed_values(self):
        interval, cap, enabled = REGISTRY['follow_interval'], REGISTRY['follow_max_chapters'], REGISTRY['follow_enabled']
        self.assertEqual((interval.dump(1.5), interval.parse('1.5')), ('1.5', 1.5))
        self.assertEqual((enabled.dump(False), enabled.parse('1')), ('0', True))
        self.assertEqual(interval.load('0.01'), float(FOLLOW_INTERVAL_HOURS.min))  # ramené dans les bornes
        self.assertEqual(cap.load('9999'), FOLLOW_MAX_CHAPTERS.max)
        self.assertEqual(cap.load('abc'), FOLLOW_MAX_CHAPTERS.default)
        self.assertEqual(REGISTRY['follow_quiet'].load('n’importe quoi'), '')
        self.assertEqual(REGISTRY['theme'].load('violet'), 'auto')
        for key, bad in (('theme', 'violet'), ('follow_max_chapters', '0'), ('follow_quiet', '7-7'), ('follow_enabled', 'oui')):
            self.assertFalse(REGISTRY[key].accepts(bad), (key, bad))
        self.assertEqual(parse_quiet('23-7'), (23, 7))


class Storage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()

    def test_save_validates_and_load_all_types_the_values(self):
        with db.connect() as c:
            settings.save(c, 'follow_interval', 12.0)
            settings.save(c, 'follow_enabled', False)
            settings.save(c, 'theme', 'dark')
            for key, bad in (('follow_interval', 500.0), ('theme', 'violet'), ('inconnu', 'x')):
                with self.assertRaises(InvalidInputError, msg=key):
                    settings.save(c, key, bad)
            values = settings.load_all(c)
            self.assertEqual((values['follow_interval'], values['follow_enabled'], values['theme']), (12.0, False, 'dark'))
            self.assertEqual(settings.interface_values(c)['theme'], 'dark')
            self.assertNotIn('follow_interval', settings.interface_values(c))


class ReaderPrefs(unittest.TestCase):
    def test_series_reading_preferences_round_trip(self):
        db.init()
        url = 'https://mangas-origines.fr/oeuvre/reglages/'
        state.save_reader_prefs(ReaderPrefsIn(urls=[url], prefs={'layout': 'double', 'cover': 'off'}))
        self.assertEqual(state.state_view()['reader'][url], {'layout': 'double', 'cover': 'off'})
        state.save_reader_prefs(ReaderPrefsIn(urls=[url], prefs={}))
        self.assertNotIn(url, state.state_view()['reader'])
        with self.assertRaises(ValueError):
            ReaderPrefsIn(urls=[url], prefs={'fit': 'zoom'})


if __name__ == '__main__':
    unittest.main()
