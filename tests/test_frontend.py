"""Tests du frontend (node:test, sans navigateur ni dépendances) lancés depuis la suite Python."""

import shutil
import subprocess
import unittest
from pathlib import Path

JS_TESTS = Path(__file__).resolve().parent / 'js'


def node_version():
    node = shutil.which('node')
    if not node:
        return None
    out = subprocess.run([node, '--version'], capture_output=True, text=True).stdout.strip().lstrip('v')
    return tuple(int(x) for x in out.split('.')[:2])


class Frontend(unittest.TestCase):
    @unittest.skipUnless(node_version() and node_version() >= (22, 7), 'Node.js 22.7 ou plus récent requis')
    def test_node_suite(self):
        r = subprocess.run(
            ['node', '--test', *map(str, sorted(JS_TESTS.glob('*.test.mjs')))], capture_output=True, text=True, timeout=120
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
