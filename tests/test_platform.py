import json
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from companion.config import Config
from companion.service import definition, service_id
from companion.sandbox import command_argv


class PlatformTests(unittest.TestCase):
    def test_service_scoped_to_home_and_no_secret(self):
        path,data=definition('/tmp/dot service',8751,'Darwin','/usr/bin/python3')
        obj=plistlib.loads(data)
        self.assertIn(str(Path('/tmp/dot service').resolve()),obj['ProgramArguments'])
        self.assertEqual(obj['Umask'],0o077)
        self.assertNotEqual(service_id('/tmp/one'),service_id('/tmp/two'))
        self.assertNotIn('api_key',data.decode())
        self.assertEqual(obj['KeepAlive'],{'SuccessfulExit':False})

    def test_cross_platform_definitions(self):
        _,linux=definition('/tmp/a % $b',8751,'Linux','/usr/bin/python3')
        self.assertIn('%% $$b',linux.decode())
        self.assertIn('Restart=on-failure',linux.decode())
        _,windows=definition('/tmp/a&b',8751,'Windows','python.exe')
        import xml.etree.ElementTree as ET
        ET.fromstring(windows)
        self.assertIn('LeastPrivilege',windows.decode('utf-16'))

    def test_sandbox_no_host_fallback_or_network(self):
        with tempfile.TemporaryDirectory() as home, patch('companion.sandbox.shutil.which',return_value='/usr/bin/docker'):
            name,args=command_argv('echo ok',home,'alpine:3.21')
            self.assertIn('--network=none',args);self.assertIn('--read-only',args)
            self.assertIn('--pull=never',args);self.assertIn('--cap-drop=ALL',args)
            self.assertIn(f'type=bind,src={Path(home).resolve()},dst=/workspace',args)
            self.assertEqual(args[-1],'echo ok')
            with self.assertRaises(ValueError):command_argv('x',home,'--privileged')
        with patch('companion.sandbox.shutil.which',return_value=None):
            with self.assertRaises(ValueError):command_argv('x','/tmp','alpine')

    def test_keychain_roundtrip_and_file_redaction(self):
        vault={}
        def write(home,revision,values):vault[revision]=values.copy()
        def read(home,revision):return vault[revision].copy()
        with tempfile.TemporaryDirectory() as home,patch('companion.credentials.write',side_effect=write),patch('companion.credentials.read',side_effect=read):
            c=Config(home);c.update({'api_key':'secret-fixture'});c.secure_credentials()
            saved=Path(home,'config.json').read_text();self.assertNotIn('secret-fixture',saved)
            self.assertNotIn(c.data['local_token'],saved)
            loaded=Config(home);self.assertEqual(loaded.data['api_key'],'secret-fixture')
            self.assertEqual(loaded.public()['credential_store'],'os')
            self.assertNotIn('_credential_revision',loaded.public())
            loaded.update({'api_key':'new-secret'});self.assertEqual(Config(home).data['api_key'],'new-secret')

    def test_keychain_failure_preserves_config(self):
        with tempfile.TemporaryDirectory() as home:
            c=Config(home);before=c.path.read_bytes()
            with patch('companion.credentials.write',side_effect=ValueError('locked')):
                with self.assertRaises(ValueError):c.secure_credentials()
            self.assertEqual(c.path.read_bytes(),before)
            self.assertNotIn('_credential_revision',c.data)

    def test_voice_route_change_drops_key(self):
        with tempfile.TemporaryDirectory() as home:
            c=Config(home);c.update({'voice_url':'https://one.example/v1','voice_api_key':'secret'})
            c.update({'voice_url':'https://two.example/v1'})
            self.assertEqual(c.data['voice_api_key'],'')
            self.assertNotIn('voice_api_key',c.public())
