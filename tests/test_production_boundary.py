"""Production archives must not depend on or include the local test adapter."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from package_fixture import package_fixture
from scripts.sync_skills import skill_contents, synchronize

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ('claude', 'openai', 'cursor', 'openclaw')
CANONICAL = 'vendor/mobilerun-skills/mcp/shared'
NOTICES = ('onboarding/LICENSE', 'mobile-tasks/LICENSE')


class ProductionBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.root = package_fixture(self)
        self.git_log = self.root / 'git-called'
        git = self.root / 'git'
        git.write_text('#!/bin/sh\ntouch git-called\nexit 99\n')
        git.chmod(0o755)

    def run_packager(self, script='scripts/package_plugins.py', *args):
        result = subprocess.run([sys.executable, '-B', script, *args], cwd=self.root,
                                env={**os.environ, 'PATH': f'{self.root}{os.pathsep}{os.environ["PATH"]}'},
                                capture_output=True, text=True)
        self.assertFalse(self.git_log.exists(), 'Packager invoked Git')
        return result

    def assert_notices(self, archive):
        for name in NOTICES:
            self.assertIn(f'skills/{name}', archive.namelist())
            self.assertEqual(archive.read(f'skills/{name}'), (self.root / CANONICAL / name).read_bytes())

    def test_packager_neither_creates_nor_overwrites_root_archives(self):
        existing = self.root / 'mobilerun-claude.zip'
        existing.write_bytes(b'legacy archive')
        result = self.run_packager()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(existing.read_bytes(), b'legacy archive')
        for provider in PROVIDERS:
            self.assertTrue((self.root / 'zip' / f'mobilerun-{provider}.zip').is_file())
            if provider != 'claude':
                self.assertFalse((self.root / f'mobilerun-{provider}.zip').exists())

    def test_production_only_fixture_packages_without_test_exporter(self):
        excluded = ('scripts/local-mcp.mjs', 'scripts/setup-local-auth.mjs',
                    'credentials.json', 'node_modules/dependency/index.js', 'skills/onboarding/.DS_Store',
                    'skills/onboarding/.cache/visible.md')
        for name in ('onboarding/.DS_Store', 'onboarding/.cache/visible.md'):
            path = self.root / CANONICAL / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (self.root / 'vendor/mobilerun-skills/.git').write_text('checkout metadata')
        runtime = {
            'claude': ('.claude-plugin/plugin.json', '.mcp.json', 'assets/icon.png'),
            'openai': ('plugin.json', 'mcp.json', 'assets/logo.svg'),
            'cursor': ('.cursor-plugin/plugin.json', 'mcp.json', 'assets/logo.svg'),
            'openclaw': ('.claude-plugin/plugin.json', '.mcp.json', 'assets/icon.png'),
        }
        canonical = self.root / CANONICAL
        skills = [f'skills/{path.relative_to(canonical).as_posix()}'
                  for path in canonical.rglob('*') if path.is_file()
                  and not any(part.startswith('.') for part in path.relative_to(canonical).parts)]
        for provider in PROVIDERS:
            package = self.root / 'plugins' / provider
            for extra in excluded:
                path = package / extra
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('should not be distributed')
        result = self.run_packager()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / 'zip/test-plugin.zip').exists())
        for provider in PROVIDERS:
            with ZipFile(self.root / 'zip' / f'mobilerun-{provider}.zip') as archive:
                self.assert_notices(archive)
                self.assertEqual(sorted(archive.namelist()), sorted([
                    'README.md', 'LICENSE', *runtime[provider], *skills,
                ]))

    def test_production_packager_refuses_stale_provider_copies(self):
        (self.root / 'plugins/openclaw/skills/onboarding/SKILL.md').write_bytes(b'stale')
        result = self.run_packager()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('out of sync', result.stderr.lower())
        self.assertFalse((self.root / 'zip').exists())

    def test_new_canonical_skill_reaches_every_production_zip(self):
        source = self.root / CANONICAL / 'foo/SKILL.md'
        source.parent.mkdir()
        source.write_bytes(b'new skill\n')
        source.with_name('empty.txt').touch()
        synchronize(self.root.resolve())
        result = self.run_packager()
        self.assertEqual(result.returncode, 0, result.stderr)
        for provider in PROVIDERS:
            with ZipFile(self.root / 'zip' / f'mobilerun-{provider}.zip') as archive:
                self.assertEqual(archive.read('skills/foo/SKILL.md'), b'new skill\n')
                self.assertEqual(archive.read('skills/foo/empty.txt'), b'')

    def test_only_test_zips_omit_openai_skill_dependencies(self):
        script = 'testing/mcp/package_plugins.py'
        (self.root / script).parent.mkdir(parents=True)
        shutil.copy2(ROOT / script, self.root / script)
        declaration = (b'dependencies:\n  tools:\n    - type: mcp\n      value: mobilerun\n'
                       b'      transport: streamable_http\n      url: https://cloud.mobilerun.ai/api/mcp/openai\n')
        for skill in ('onboarding', 'mobile-tasks'):
            path = self.root / CANONICAL / skill / 'agents/openai.yaml'
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(declaration)
        (self.root / CANONICAL / 'onboarding/agents/notes.md').write_text('Keep this asset.')
        profile_skill = self.root / 'vendor/mobilerun-skills/mcp/openai/device-fleet'
        profile_skill.mkdir()
        (profile_skill / 'SKILL.md').write_bytes(b'OpenAI fleet skill.\r\n')
        test_config = self.root / 'plugins/test-plugin/skills.json'
        test_config.write_text(json.dumps({'profile': 'openai', 'exclude': ['account-and-billing']}))
        shutil.rmtree(self.root / 'plugins/test-plugin/skills/account-and-billing')
        for plugin in ('openai', 'test-plugin'):
            (self.root / 'plugins' / plugin / 'skills/device-fleet/LICENSE').unlink()
        synchronize(self.root.resolve())
        inventory = skill_contents(self.root, self.root / 'plugins/test-plugin')
        excluded = {name for name in inventory if Path(name).match('skills/*/agents/openai.yaml')}
        for args in (('scripts/package_plugins.py',), ('scripts/package_test_plugin.py',),
                     (script, '--url', 'https://example.test/mcp/openai')):
            result = self.run_packager(*args)
            self.assertEqual(result.returncode, 0, result.stderr)

        for name in ('test-plugin.zip', 'test-plugin-claude.zip', 'test-plugin-openai.zip'):
            with self.subTest(archive=name), ZipFile(self.root / 'zip' / name) as archive:
                names = [name for name in archive.namelist() if name.startswith('skills/')]
                self.assertFalse(any(name.endswith('/agents/openai.yaml') for name in names))
                self.assertCountEqual(names, set(inventory) - excluded)
                self.assertEqual(archive.read('skills/device-fleet/SKILL.md'), b'OpenAI fleet skill.\r\n')
                self.assertNotIn('skills/device-fleet/LICENSE', names)
                self.assertNotIn('skills/account-and-billing/SKILL.md', names)
        for provider in PROVIDERS:
            with self.subTest(provider=provider), ZipFile(self.root / 'zip' / f'mobilerun-{provider}.zip') as archive:
                expected = skill_contents(self.root, self.root / 'plugins' / provider)
                self.assertCountEqual([name for name in archive.namelist() if name.startswith('skills/')], expected)
                self.assertIn('skills/account-and-billing/SKILL.md', archive.namelist())
                self.assertEqual(archive.read('skills/device-fleet/SKILL.md'),
                                 b'OpenAI fleet skill.\r\n' if provider == 'openai'
                                 else (self.root / CANONICAL / 'device-fleet/SKILL.md').read_bytes())
                for skill in ('onboarding', 'mobile-tasks'):
                    name = f'skills/{skill}/agents/openai.yaml'
                    if provider == 'openai':
                        self.assertEqual(archive.read(name), declaration)
                    else:
                        self.assertNotIn(name, archive.namelist())

    def test_selected_test_package_is_checked_and_exported_without_git(self):
        package = self.root / 'custom'
        shutil.copytree(self.root / 'plugins/test-plugin', package)
        output = self.root / 'selected.zip'
        script = 'scripts/package_test_plugin.py'
        args = ('--package', str(package), '--output', str(output))
        result = self.run_packager(script, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        with ZipFile(output) as archive:
            self.assert_notices(archive)
        original = output.read_bytes()
        (package / 'skills/onboarding/LICENSE').write_bytes(b'stale')
        result = self.run_packager(script, *args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('out of sync', result.stderr.lower())
        self.assertEqual(output.read_bytes(), original)
        (package / 'skills/onboarding/LICENSE').write_bytes(
            (self.root / CANONICAL / 'onboarding/LICENSE').read_bytes())
        (package / 'skills/onboarding/unexpected.md').touch()
        result = self.run_packager(script, *args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('out of sync', result.stderr.lower())
        self.assertEqual(output.read_bytes(), original)

    def test_selected_package_beneath_symlinked_provider_root_is_rejected(self):
        package = self.root / 'plugins' / 'test-plugin'
        providers = (self.root / 'plugins').rename(self.root / 'other')
        (self.root / 'plugins').symlink_to(providers, target_is_directory=True)
        output = self.root / 'selected.zip'
        result = self.run_packager('scripts/package_test_plugin.py', '--package', str(package),
                                   '--output', str(output))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('symlink', result.stderr)
        self.assertFalse(output.exists())

    def test_selected_package_checks_lexical_paths_under_a_repo_ancestor_alias(self):
        package = self.root / 'custom'
        shutil.copytree(self.root / 'plugins/test-plugin', package)
        alias = self.root / 'plugins' / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        output = self.root / 'selected.zip'
        with tempfile.TemporaryDirectory() as directory:
            parent_alias = Path(directory) / 'parent'
            parent_alias.symlink_to(self.root.parent, target_is_directory=True)
            repo = parent_alias / self.root.name
            script = 'scripts/package_test_plugin.py'
            for path, error in ((self.root / 'plugins/alias/custom', 'symlink'),
                                (repo / 'plugins/alias/custom', 'symlink'),
                                (repo / 'plugins/../custom', 'Unsafe package path')):
                with self.subTest(path=path):
                    result = self.run_packager(script, '--package', str(path), '--output', str(output))
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn(error, result.stderr)
                    self.assertFalse(output.exists())
            result = self.run_packager(script, '--package', str(repo / 'custom'), '--output', str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.is_file())

    def test_selected_package_outside_repo_is_rejected(self):
        output = self.root / 'selected.zip'
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / 'custom'
            shutil.copytree(self.root / 'plugins/test-plugin', package)
            result = self.run_packager('scripts/package_test_plugin.py', '--package', str(package),
                                       '--output', str(output))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('outside repository', result.stderr)
        self.assertFalse(output.exists())

    def test_remote_wrapper_uses_canonical_body_and_notices_without_git(self):
        script = 'testing/mcp/package_plugins.py'
        (self.root / script).parent.mkdir(parents=True)
        shutil.copy2(ROOT / script, self.root / script)
        url = 'https://example.test/mcp/openai'
        result = self.run_packager(script, '--url', url)
        self.assertEqual(result.returncode, 0, result.stderr)
        _, _, body = (self.root / CANONICAL / 'onboarding/SKILL.md').read_bytes().partition(b'\n---\n')
        self.assertTrue(body.strip())
        for provider in ('claude', 'openai'):
            with ZipFile(self.root / 'zip' / f'test-plugin-{provider}.zip') as archive:
                self.assert_notices(archive)
                onboarding = archive.read('skills/onboarding/SKILL.md')
                wrapper = onboarding.removesuffix(body)
                self.assertNotEqual(wrapper, onboarding)
                self.assertIn(url.encode(), wrapper)
                self.assertIn(b'No client authentication', wrapper)
                self.assertNotIn(b'complete browser sign-in', wrapper)
                self.assertEqual(wrapper.count(b'\n---\n'), 1)

    def test_remote_packager_refuses_stale_provider_copies(self):
        script = 'testing/mcp/package_plugins.py'
        (self.root / script).parent.mkdir(parents=True)
        shutil.copy2(ROOT / script, self.root / script)
        args = ('--url', 'https://example.test/mcp/openai')
        for provider in ('claude', 'test-plugin'):
            with self.subTest(provider=provider):
                skill = self.root / 'plugins' / provider / 'skills/mobile-tasks/SKILL.md'
                original = skill.read_bytes()
                skill.write_bytes(b'stale')
                result = self.run_packager(script, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root / 'zip').exists())
                skill.write_bytes(original)
        result = self.run_packager(script, *args)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_connectors_leave_existing_archive_untouched(self):
        variants = [
            {'command': 'node', 'args': ['local-mcp.mjs'], 'env': {'TOKEN': 'secret'}},
            {'type': 'http', 'url': 'http://localhost:3000/mcp'},
            {'type': 'http', 'url': 'https://cloud.mobilerun.ai/api/mcp/claude', 'headers': {'Authorization': 'secret'}},
        ]
        for connector in variants:
            with self.subTest(connector=connector):
                config = self.root / 'plugins/claude/.mcp.json'
                config.write_text(json.dumps({'mcpServers': {'mobilerun': connector}}))
                output = self.root / 'zip/mobilerun-claude.zip'
                output.parent.mkdir(exist_ok=True)
                output.write_bytes(b'existing archive')
                result = self.run_packager()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(output.read_bytes(), b'existing archive')


if __name__ == '__main__':
    unittest.main()
