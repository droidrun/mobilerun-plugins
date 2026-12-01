"""Content/distribution contracts, not proof of live billing or host behavior."""
from pathlib import Path
import unittest

from scripts.sync_skills import SKILL_FILES, check

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / 'vendor/mobilerun-skills'
PROVIDERS = ('claude', 'cursor', 'openai', 'openclaw', 'test-plugin')
FILES = {'onboarding/SKILL.md', 'onboarding/LICENSE', 'mobile-tasks/SKILL.md',
         'mobile-tasks/LICENSE', 'mobile-tasks/references/tasks.md',
         'mobile-tasks/references/device-controls.md', 'mobile-tasks/references/features.md'}


class SharedSkillTests(unittest.TestCase):
    def test_every_package_has_exactly_the_canonical_skill_assets(self):
        self.assertCountEqual(SKILL_FILES, [f'skills/{name}' for name in FILES])
        self.assertEqual(check(ROOT, providers=PROVIDERS), [])

    def test_native_skill_slugs_and_notice(self):
        for name in ('onboarding', 'mobile-tasks'):
            with self.subTest(name=name):
                text = (CANONICAL / name / 'SKILL.md').read_text()
                self.assertRegex(text, rf'^---\nname: {name}\ndescription: Use when[^\n]+\n---\n')
                self.assertIn(b'MIT License', (CANONICAL / name / 'LICENSE').read_bytes())
