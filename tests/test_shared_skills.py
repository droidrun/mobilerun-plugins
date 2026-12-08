"""Content/distribution contracts, not proof of live billing or host behavior."""
from pathlib import Path
import unittest

from package_fixture import package_fixture
from scripts.sync_skills import check

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / 'plugins/claude/skills'
PROVIDERS = ('claude', 'cursor', 'openai', 'openclaw', 'test-plugin')


class SharedSkillTests(unittest.TestCase):
    def test_every_package_has_exactly_the_canonical_skill_assets(self):
        self.assertEqual(check(package_fixture(self), providers=PROVIDERS), [])

    def test_native_skill_slugs_and_notice(self):
        for name in ('onboarding', 'mobile-tasks', 'account-and-billing', 'device-fleet'):
            with self.subTest(name=name):
                text = (CANONICAL / name / 'SKILL.md').read_text()
                self.assertRegex(text, rf'^---\nname: {name}\ndescription: [^\n]*\S[^\n]*\n---\n')
                self.assertIn(b'MIT License', (CANONICAL / name / 'LICENSE').read_bytes())
