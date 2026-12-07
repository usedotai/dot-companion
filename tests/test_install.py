import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('installer', REPO/'scripts/install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='companion-install-test-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)/'path with spaces'
        self.source = Path(self.tmp.name)/'source'
        (self.source/'companion').mkdir(parents=True)
        for name in ('pyproject.toml','requirements.lock','companion/server.py'):
            (self.source/name).write_text('fixture')

    def run_install(self, digest, failure=None):
        def fake_step(command, root, label):
            if command[1:3] == ['-m','venv']:
                binary = Path(command[3])/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
                binary.parent.mkdir(parents=True); binary.touch()
            if label == failure: raise RuntimeError('fixture failure')
        with patch.object(installer, 'run_step', side_effect=fake_step):
            installer.main(['--source', str(self.source), '--root', str(self.root), '--release-id', digest])
        return json.loads((self.root/'installation.json').read_text())

    def test_repeat_verified_release_reuses_runtime_and_state(self):
        first = self.run_install('first')
        marker = self.root/'conversation.sqlite'; marker.write_bytes(b'preserve me')
        second = self.run_install('first')
        self.assertEqual(first, second)
        self.assertEqual(len(list((self.root/'runtimes').iterdir())), 1)
        self.assertEqual(marker.read_bytes(), b'preserve me')

    def test_failed_upgrade_preserves_launcher_and_manifest(self):
        self.run_install('first')
        launcher = self.root/('dot-companion.cmd' if os.name=='nt' else 'dot-companion')
        before = launcher.read_bytes(), (self.root/'installation.json').read_bytes()
        with self.assertRaises(RuntimeError): self.run_install('second', 'Installing Companion dependencies')
        self.assertEqual(before, (launcher.read_bytes(), (self.root/'installation.json').read_bytes()))
        self.assertEqual(len(list((self.root/'runtimes').iterdir())), 1)

    def test_rollback_restores_release_identity_and_allows_upgrade(self):
        first = self.run_install('first'); second = self.run_install('second')
        installer.main(['--root', str(self.root), '--rollback'])
        rolled = json.loads((self.root/'installation.json').read_text())
        self.assertEqual(rolled['current'], first['current'])
        self.assertEqual(rolled['release_id'], 'first')
        self.assertEqual(rolled['previous'], second['current'])
        third = self.run_install('second')
        self.assertNotEqual(third['current'], first['current'])

    def test_install_lock_blocks_concurrent_installation(self):
        (self.root/'.install-lock').mkdir(parents=True)
        result = subprocess.run([sys.executable, str(REPO/'scripts/install.py'), '--root', str(self.root)], text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Another installer is running', result.stderr)
        self.assertFalse((self.root/'installation.json').exists())

    @unittest.skipIf(os.name=='nt', 'POSIX bootstrap')
    def test_bootstrap_rejects_bad_download_before_execution(self):
        script = REPO/'install.sh'
        if not script.exists(): self.skipTest('Bootstrap distributed separately from source archive')
        bin_dir = Path(self.tmp.name)/'bin'; bin_dir.mkdir()
        for name, body in {
            'uname': '#!/bin/sh\nif [ "$1" = -s ]; then echo Darwin; else echo arm64; fi\n',
            'curl': '#!/bin/sh\nwhile [ "$#" -gt 0 ]; do if [ "$1" = -o ]; then shift; printf corrupt > "$1"; exit 0; fi; shift; done\n',
        }.items():
            path = bin_dir/name; path.write_text(body); path.chmod(0o700)
        result = subprocess.run(['bash', str(script), '--root', str(self.root), '--no-open'], env={**os.environ,'PATH':str(bin_dir)+os.pathsep+os.environ['PATH']}, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('checksum did not match', result.stderr)
        self.assertFalse((self.root/'runtimes').exists())


if __name__ == '__main__': unittest.main()
