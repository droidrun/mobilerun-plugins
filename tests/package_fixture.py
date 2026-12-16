"""Offline package fixture independent of the checkout's submodule and ZIPs."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from scripts.sync_skills import CANONICAL, SHARED, synchronize

ROOT = Path(__file__).resolve().parents[1]


def package_fixture(test, *, build=False):
    temporary = tempfile.TemporaryDirectory()
    test.addCleanup(temporary.cleanup)
    root = Path(temporary.name).resolve()
    shutil.copytree(ROOT / 'plugins', root / 'plugins', ignore=shutil.ignore_patterns('skills'))
    shutil.copytree(ROOT / 'scripts', root / 'scripts', ignore=shutil.ignore_patterns('__pycache__'))
    mcp = root / CANONICAL / 'mcp'
    for profile in ('claude', 'cursor', 'full', 'openai', 'openclaw'):
        (mcp / profile).mkdir(parents=True)
        (mcp / profile / 'README.md').write_text('Profile guidance, not a skill.\n')
    for skill in ('onboarding', 'mobile-tasks', 'account-and-billing', 'device-fleet'):
        directory = root / CANONICAL / SHARED / skill
        directory.mkdir(parents=True)
        (directory / 'SKILL.md').write_text(f'---\nname: {skill}\ndescription: Fixture skill\n---\n\nFixture body.\n')
        (directory / 'LICENSE').write_text('MIT License\n')
    references = mcp / 'shared/mobile-tasks/references'
    references.mkdir()
    (references / 'tasks.md').write_text('Fixture task reference.\n')
    synchronize(root)
    if build:
        for script in ('scripts/package_plugins.py', 'scripts/package_test_plugin.py'):
            result = subprocess.run([sys.executable, '-B', script], cwd=root, capture_output=True, text=True)
            test.assertEqual(result.returncode, 0, result.stderr)
    return root
