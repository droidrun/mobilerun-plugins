"""Selected provider routing and archive parity; not deployment verification."""
import json
from pathlib import Path
import unittest
import zipfile

from package_fixture import package_fixture

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    'claude': ('.mcp.json', 'claude'),
    'cursor': ('mcp.json', 'cursor'),
    'openai': ('mcp.json', 'openai'),
    # OpenClaw retains the base route pending its dedicated profile.
    'openclaw': ('.mcp.json', None),
    'hermes': ('mcp.json', 'hermes'),
    'test-plugin': ('mcp.json', 'local'),
}


class ProviderProfileTests(unittest.TestCase):
    def test_hermes_gates_remote_calls_and_bundles_skills(self):
        package = ROOT / 'plugins/hermes'
        manifest = json.loads((package / 'plugin.json').read_text())
        self.assertEqual(manifest['extensions']['com.nousresearch.hermes']['servers'],
                         {'mobilerun': {'trust': 'untrusted'}})
        self.assertEqual(json.loads((package / 'mcp.json').read_text())['mcpServers']['mobilerun']['type'],
                         'streamable-http')
        for skill in ('onboarding', 'mobile-tasks'):
            self.assertTrue((package / 'skills' / skill / 'SKILL.md').is_file())

    def test_every_package_selects_its_public_provider_profile(self):
        for package, (config, profile) in PACKAGES.items():
            with self.subTest(package=package):
                servers = json.loads((ROOT/'plugins'/package/config).read_text())['mcpServers']
                skills = json.loads((ROOT/'plugins'/package/'skills.json').read_text())
                self.assertEqual(skills, {'profile': 'openai' if profile == 'local' else 'openclaw' if profile == 'hermes' else profile or 'full',
                                          'exclude': []})
                self.assertEqual(len(servers), 1)
                server = next(iter(servers.values()))
                if profile == 'local':
                    self.assertEqual(server, {'type': 'stdio', 'command': 'node',
                                              'args': ['${PLUGIN_ROOT}/scripts/local-mcp.mjs']})
                    self.assertIn('http://localhost:8080/mcp/openai',
                                  (ROOT/'plugins'/package/'scripts/local-mcp.mjs').read_text())
                else:
                    expected = 'https://cloud.mobilerun.ai/api/mcp' + (f'/{profile}' if profile else '')
                    self.assertEqual(server['url'], expected)
                    self.assertNotIn('command', server)
                    self.assertNotIn('headers', server)

    def test_zip_exports_match_provider_connections(self):
        root = package_fixture(self, build=True)
        for package, (config, profile) in PACKAGES.items():
            with self.subTest(package=package):
                filename = 'test-plugin.zip' if package == 'test-plugin' else f'mobilerun-{package}.zip'
                path = root/'zip'/filename
                self.assertTrue(path.is_file(), f'Missing refreshed archive: {filename}')
                with zipfile.ZipFile(path) as archive:
                    self.assertIsNone(archive.testzip())
                    source_config = (ROOT/'plugins'/package/config).read_bytes()
                    servers = json.loads(archive.read(config))['mcpServers']
                    if profile == 'local':
                        self.assertEqual(servers, {'mobilerun-test': json.loads(source_config)['mcpServers']['test-plugin']})
                        self.assertEqual(archive.read('scripts/local-mcp.mjs'),
                                         (ROOT/'plugins'/package/'scripts/local-mcp.mjs').read_bytes())
                        self.assertIn(b'http://localhost:8080/mcp/openai', archive.read('scripts/local-mcp.mjs'))
                    else:
                        self.assertEqual(archive.read(config), source_config)
                        expected = 'https://cloud.mobilerun.ai/api/mcp' + (f'/{profile}' if profile else '')
                        self.assertEqual(next(iter(servers.values()))['url'], expected)


if __name__ == '__main__':
    unittest.main()
