"""Publication checks on distributable content, not on live account behavior."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import zipfile
from source_files import source_files

ROOT = Path(__file__).resolve().parents[1]


class PublicationSafetyTests(unittest.TestCase):
    def test_local_artifacts_are_ignored_without_hiding_examples(self):
        ignored = (
            'reports/precommit-check.md', 'zip/example.zip', 'mobilerun-cursor.zip',
            '.env', 'plugins/test-plugin/.env', 'plugins/test-plugin/.env.local',
            '.config/mobilerun/local-mcp.json', 'local-mcp.json', 'credentials.json',
        )
        public = ('plugins/test-plugin/.env.example', 'plugins/claude/skills/onboarding/SKILL.md')
        for name in (*ignored, *public):
            with self.subTest(path=name):
                result = subprocess.run(
                    ['git', 'check-ignore', '--no-index', '-q', name],
                    cwd=ROOT, capture_output=True,
                )
                self.assertIn(result.returncode, (0, 1))
                self.assertEqual(result.returncode == 0, name in ignored)

    # Split example patterns so this public test does not contain a real private URL,
    # personal path, credential, or proprietary identifier itself.
    forbidden = {
        'private workspace link': re.compile(
            r'https?://(?:app\.' + r'notion\.com|(?:www\.)?' + r'notion\.so|linear\.app)/'),
        'personal absolute path': re.compile(
            r'/(?:Users|home)/[A-Za-z0-9_.-]+/|/private/var/|[A-Z]:\\Users\\'),
        'private key material': re.compile(
            r'-----BEGIN (?:RSA |EC |OPENSSH )?' + r'PRIVATE KEY-----'),
        'credential literal': re.compile(
            r'gh[pousr]_[A-Za-z0-9]{24,}|github_pat_[A-Za-z0-9_]{30,}'
            r'|sk-[A-Za-z0-9_-]{24,}|AKIA[A-Z0-9]{16}'
            r'|eyJ[A-Za-z0-9_-]{12,}\.eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}'),
        'internal source path': re.compile(
            r'\b(?:packages|apps)/[A-Za-z0-9_./-]+\.(?:ts|tsx)\b'),
        'hard-coded credit entitlement': re.compile(
            r'\b\d[\d,]*[ -]+(?:monthly[ -]+|one-off[ -]+)?credits?\b', re.I),
    }

    def check_content(self, label, content):
        for category, pattern in self.forbidden.items():
            # Do not include matched secret values in assertion output.
            self.assertFalse(bool(pattern.search(content)), f'{label}: {category}')

    def test_public_text_excludes_private_material(self):
        files = [p for p in source_files(ROOT)
                 if p == ROOT / 'README.md' or (
                     p.relative_to(ROOT).parts[0] in {'plugins', 'docs', '.agents', '.cursor-plugin'}
                     and p.suffix in {'.md', '.json', '.svg', '.ts', '.tsx', '.mjs', '.css', '.html'})]
        for path in files:
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.check_content(str(path.relative_to(ROOT)), path.read_text())

    def test_internal_records_are_not_in_public_tree(self):
        self.assertFalse((ROOT / 'docs' / 'superpowers').exists())
        self.assertFalse((ROOT / '.superpowers').exists())
        self.assertFalse(list((ROOT / 'docs').rglob('local-preflight-*.md')))

    def test_future_work_plans_are_not_published(self):
        self.assertFalse(list((ROOT / 'docs' / 'marketplace-testing').rglob('*')))
        for path in [p for p in source_files(ROOT) if p.suffix == '.md'
                     and (p == ROOT / 'README.md' or p.relative_to(ROOT).parts[0] == 'plugins')]:
            self.assertNotIn('docs/marketplace-testing/', path.read_text())

    def test_upload_archives_exclude_private_material_and_match_sources(self):
        from package_fixture import package_fixture
        root = package_fixture(self, build=True)
        for provider in ('claude', 'openai', 'openclaw'):
            with self.subTest(provider=provider):
                self.check_archive(root / 'plugins' / provider, root / 'zip' / f'mobilerun-{provider}.zip')

    def test_publication_scan_accepts_binary_skill_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / 'plugin'
            name = 'skills/foo/assets/model.bin'
            asset = package / name
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b'\xff\x00\x80asset')
            archive_path = root / 'plugin.zip'
            with zipfile.ZipFile(archive_path, 'w') as archive:
                archive.write(asset, name)
            self.check_archive(package, archive_path)

    def check_archive(self, package, archive_path):
        expected = {}
        for path in package.rglob('*'):
            relative = path.relative_to(package)
            if relative.as_posix() == 'skills.json':
                continue
            if relative.parts[0] == 'skills' and any(part.startswith('.') for part in relative.parts[1:]):
                continue
            if path.is_file():
                expected[relative.as_posix()] = path.read_bytes()
        with zipfile.ZipFile(archive_path) as archive:
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            self.assertEqual(len(entries), len(expected))
            self.assertEqual({entry.filename for entry in entries}, set(expected))
            for entry in entries:
                data = archive.read(entry.filename)
                label = f'{package.name}/{entry.filename}'
                self.assertTrue(data == expected[entry.filename], f'{label}: stale archive')
                # Keep invalid UTF-8 bytes without hiding ASCII markers in binary assets.
                self.check_content(label, data.decode('utf-8', errors='surrogateescape'))


if __name__ == '__main__':
    unittest.main()
