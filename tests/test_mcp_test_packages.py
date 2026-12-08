"""Repeatable remote test artifacts must never mutate production packages."""
import hashlib
import importlib.util
import json
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from package_fixture import package_fixture
from scripts.sync_skills import skill_contents

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'testing/mcp/package_plugins.py'
URL = 'https://example.test/mcp/openai'


class MCPTestPackageTests(unittest.TestCase):
    def load_builder(self):
        self.assertTrue(SCRIPT.is_file(), 'Tracked remote test package builder missing')
        spec = importlib.util.spec_from_file_location('mcp_test_package_builder', SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.ROOT = package_fixture(self)
        return module

    def test_builds_both_provider_formats_and_current_skills(self):
        builder = self.load_builder()
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (ROOT / 'plugins').rglob('*') if p.is_file()}
        with tempfile.TemporaryDirectory() as folder:
            outputs = builder.build_packages(URL, Path(folder))
            self.assertEqual({p.name for p in outputs},
                             {'test-plugin-openai.zip', 'test-plugin-claude.zip'})
            for output in outputs:
                with self.subTest(output=output.name), zipfile.ZipFile(output) as archive:
                    self.assertIsNone(archive.testzip())
                    claude = 'claude' in output.name
                    config = json.loads(archive.read('.mcp.json' if claude else 'mcp.json'))
                    self.assertEqual(config['mcpServers'], {
                        'mobilerun-test': {'type': 'http' if claude else 'streamable-http', 'url': URL},
                    })
                    manifest = json.loads(archive.read('.claude-plugin/plugin.json' if claude else 'plugin.json'))
                    self.assertEqual(manifest['name'], 'mobilerun-test')
                    self.assertEqual(manifest['version'], '0.4.0')
                    if claude:
                        self.assertEqual(manifest['displayName'], 'Mobilerun (Test)')
                        self.assertEqual(manifest['icon'], 'assets/icon.png')
                        self.assertEqual(archive.read('assets/icon.png'),
                                         (ROOT / 'plugins/claude/assets/icon.png').read_bytes())
                    else:
                        interface = manifest['extensions']['com.openai']['interface']
                        self.assertEqual(interface['displayName'], 'Mobilerun (Test)')
                        self.assertEqual(interface['logo'], './assets/logo.svg')
                        self.assertEqual(interface['composerIcon'], './assets/logo.svg')
                        self.assertEqual(archive.read('assets/logo.svg'),
                                         (ROOT / 'plugins/openai/assets/logo.svg').read_bytes())
                    self.assertCountEqual([name for name in archive.namelist() if name.startswith('skills/')],
                                          [name for name in skill_contents(builder.ROOT, builder.ROOT / 'plugins/test-plugin')
                                           if not Path(name).match('skills/*/agents/openai.yaml')])
                    self.assertIn('skills/mobile-tasks/references/tasks.md', archive.namelist())
                    self.assertFalse(any(n.startswith('scripts/') for n in archive.namelist()))
                    readme = archive.read('README.md').decode()
                    self.assertIn('ChatGPT Work' if not claude else 'Claude', readme)
        self.assertEqual(before, {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in before})

    def test_invalid_urls_fail_without_touching_outputs(self):
        builder = self.load_builder()
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'test-plugin-openai.zip'
            output.write_bytes(b'keep')
            for url in ['http://example.test/mcp/openai', 'https://user:secret@example.test/mcp/openai',
                        'https://@example.test/mcp/openai', 'https://:pass@example.test/mcp/openai',
                        'https://example.test/mcp/openai?key=secret', 'https://example.test/mcp/openai#x',
                        'https://example.test/wrong', 'https://example.test/mcp/openai\n',
                        'https://example.test:bad/mcp/openai']:
                with self.subTest(url=url), self.assertRaises(ValueError):
                    builder.build_packages(url, Path(folder))
                self.assertEqual(output.read_bytes(), b'keep')

    def test_remote_builds_without_excluded_shared_onboarding(self):
        builder = self.load_builder()
        source = builder.ROOT / 'plugins/test-plugin'
        # A synchronized fixture with no onboarding in the test plugin's inventory.
        (source / 'skills.json').write_text(json.dumps({'profile': 'openai', 'exclude': ['onboarding']}))
        (source / 'skills/onboarding/SKILL.md').unlink()
        (source / 'skills/onboarding/LICENSE').unlink()
        (source / 'skills/onboarding').rmdir()
        for output in builder.build_packages(URL, builder.ROOT / 'zip'):
            with self.subTest(output=output), zipfile.ZipFile(output) as archive:
                self.assertNotIn('skills/onboarding/SKILL.md', archive.namelist())
                if 'openai' in output.name:
                    manifest = json.loads(archive.read('plugin.json'))
                    self.assertNotIn('onboardingSkill', manifest['extensions']['com.openai'])

    def test_deterministic_allowlisted_output_and_no_standard_zip_overwrite(self):
        builder = self.load_builder()
        with tempfile.TemporaryDirectory() as folder:
            outdir = Path(folder)
            standard = outdir / 'test-plugin.zip'
            standard.write_bytes(b'standard local package')
            first = {p.name: p.read_bytes() for p in builder.build_packages(URL, outdir)}
            second = {p.name: p.read_bytes() for p in builder.build_packages(URL, outdir)}
            self.assertEqual(first, second)
            self.assertEqual(standard.read_bytes(), b'standard local package')
            for blob in first.values():
                with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                    for name in archive.namelist():
                        self.assertNotIn(b'dr_sk_', archive.read(name))
                        self.assertFalse(name.startswith('/') or '..' in Path(name).parts)

    def test_symlinked_outputs_are_rejected_without_replacing_targets(self):
        builder = self.load_builder()
        with tempfile.TemporaryDirectory() as folder:
            outdir = Path(folder)
            victim = outdir / 'victim'
            victim.write_bytes(b'keep')
            (outdir / 'test-plugin-claude.zip').symlink_to(victim)
            with self.assertRaises(ValueError):
                builder.build_packages(URL, outdir)
            self.assertEqual(victim.read_bytes(), b'keep')
            self.assertFalse((outdir / 'test-plugin-openai.zip').exists())


if __name__ == '__main__':
    unittest.main()
