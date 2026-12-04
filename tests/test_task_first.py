"""Task reference distribution contract."""
import unittest

from testing.mcp import package_plugins as remote

REFERENCE = 'skills/mobile-tasks/references/tasks.md'


class TaskFirstTests(unittest.TestCase):
    def test_task_reference_is_in_both_remote_test_packages(self):
        for provider in ('claude', 'openai'):
            self.assertIn(REFERENCE, remote.package_contents(provider, 'https://example.com/mcp/openai'))
