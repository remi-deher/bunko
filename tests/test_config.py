"""Variables d'environnement : déclarées une fois (`config.ENVIRONMENT`), lues par `config`, documentées."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from bunko import config

# Variables du système lues par la session de navigateur (affichage Weston), pas des réglages de Bunko.
SYSTEM = {'XDG_RUNTIME_DIR', 'WAYLAND_DISPLAY', 'DISPLAY'}


class Environment(unittest.TestCase):
    def test_accessors_read_at_call_time_with_declared_defaults(self):
        with patch.dict(os.environ, {'BUNKO_SEARCH_IDLE': '42', 'BUNKO_TRUST_PROXY': 'yes'}):
            self.assertEqual(config.env_int('BUNKO_SEARCH_IDLE'), 42)
            self.assertTrue(config.env_flag('BUNKO_TRUST_PROXY'))
        with patch.dict(os.environ, {'BUNKO_JOB_IDLE_TIMEOUT': 'abc'}):
            self.assertEqual(config.env_float('BUNKO_JOB_IDLE_TIMEOUT'), 600.0)  # illisible : défaut déclaré
        with patch.dict(os.environ, clear=True):
            self.assertEqual(config.env('BUNKO_HOST'), '127.0.0.1')
            self.assertIsNone(config.env('BUNKO_CHROME'))
        with self.assertRaises(KeyError):
            config.env('BUNKO_INCONNUE')

    def test_no_variable_is_read_outside_config(self):
        for path in (ROOT / 'src' / 'bunko').rglob('*.py'):
            if path.name == 'config.py':
                continue
            text = path.read_text(encoding='utf-8')
            for name in re.findall(r"""os\.(?:environ\.get|getenv)\(\s*['"]([A-Z_]+)""", text):
                self.assertIn(name, SYSTEM, f'{path.name} lit {name} : passez par config.env')
            for name in re.findall(r"""\b(?:env|get)\(\s*['"]((?:BUNKO|MANGA)_[A-Z_]+)""", text):
                self.assertIn(name, config.ENVIRONMENT, f'{path.name} : {name} n’est pas déclarée dans config.ENVIRONMENT')

    def test_every_public_variable_is_documented(self):
        doc = (ROOT / 'docs' / 'configuration.md').read_text(encoding='utf-8')
        for name, var in config.ENVIRONMENT.items():
            if var.public:
                self.assertIn(name, doc, f'{name} manque dans docs/configuration.md')
        for prefix in config.SERIES_OVERRIDE_PREFIXES:
            self.assertIn(prefix, doc)


if __name__ == '__main__':
    unittest.main()
