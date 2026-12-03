"""Task-first entrypoint and reference distribution contracts."""
from pathlib import Path
import unittest

from testing.mcp import package_plugins as remote

CANONICAL = Path(__file__).resolve().parents[1] / 'vendor/mobilerun-skills/mcp/skills'
REFERENCE = 'skills/mobile-tasks/references/tasks.md'


class TaskFirstTests(unittest.TestCase):
    def test_ready_before_task_submission(self):
        text = (CANONICAL / 'mobile-tasks/SKILL.md').read_text().lower()
        first = text.split('## core loop', 1)[1].split('\n2.', 1)[0]
        self.assertIn('`ready` before `run_task`', first)
        self.assertIn('references/device-controls.md', first)

    def test_cloud_phone_creation_requires_user_confirmation_in_cloud(self):
        mobile = (CANONICAL / 'mobile-tasks/SKILL.md').read_text().lower()
        onboarding = (CANONICAL / 'onboarding/SKILL.md').read_text().lower()
        dashboard = (CANONICAL / 'account-and-billing/references/cloud-dashboard.md').read_text().lower()
        self.assertIn('route every new cloud phone and account purchases through `account-and-billing`, '
                      'even if the user already asked to create a phone', mobile)
        self.assertIn('for other new devices, obtain approval unless the user already authorized creation', mobile)
        self.assertIn('use `account-and-billing` to obtain approval before creating a cloud phone', onboarding)
        for term in ('do not call `create_device` to create a cloud phone',
                     'a request to create a phone is not consent to the workspace default',
                     '**new device**', 'select **per-minute** or **subscription**',
                     'review any charges and confirm creation', 'do not switch modes without the user\'s approval',
                     'continue once the new device id is available'):
            self.assertIn(term, dashboard)

    def test_autonomous_execution_and_safety(self):
        skill = (CANONICAL / 'mobile-tasks/SKILL.md').read_text().lower()
        tasks = (CANONICAL / 'mobile-tasks/references/tasks.md').read_text().lower()
        devices = (CANONICAL / 'mobile-tasks/references/device-controls.md').read_text().lower()
        onboarding = (CANONICAL / 'onboarding/SKILL.md').read_text().lower()
        for term in ('best ready', 'resume', 'reasonable', 'expected output',
                     'device', 'task id', 'do not narrate', 'new device', 'purchases',
                     'plan changes', 'deleting', 'third parties', 'credentials'):
            self.assertIn(term, skill)
        self.assertIn('ambiguous submission', tasks)
        self.assertIn('do not duplicate', tasks)
        self.assertIn('retry only as described in the task guidance', skill)
        self.assertIn('retry once', tasks)
        self.assertIn('resume', devices)
        self.assertIn('resume', onboarding)
        self.assertNotIn('resume a stopped device without appropriate authorization', devices + onboarding)
        self.assertNotIn('ask before creating devices or starting long', skill)

    def test_resume_cleanup_and_transition(self):
        for name in ('onboarding/SKILL.md',
                     'mobile-tasks/references/device-controls.md'):
            text = (CANONICAL / name).read_text().lower()
            self.assertIn('`stopped` after resume', text)
            self.assertIn('continue polling within the budget after a successful resume', text)
            self.assertIn('5 minutes or 10 calls', text)
            self.assertIn('unless the user wants it left running', text)
            self.assertNotIn('stop immediately on `stopped`', text)
            self.assertNotIn('stop immediately on `terminated` or `stopped`', text)
            self.assertNotIn('always stop a device resumed for the task', text)
            self.assertIn('minutes', text)
        tasks = (CANONICAL / 'mobile-tasks/references/tasks.md').read_text().lower()
        self.assertIn('resumed for the task', tasks)
        self.assertIn('leave it running', tasks)
        self.assertIn('stopping is within scope', tasks)
        self.assertNotIn('always stop a device', tasks)

    def test_task_purchase_prohibition(self):
        tasks = (CANONICAL / 'mobile-tasks/references/tasks.md').read_text().lower()
        self.assertIn('never initiate purchases', tasks)
        self.assertNotIn('entering credentials, purchases, data deletion', tasks)

    def test_approval_does_not_override_commerce_restrictions(self):
        for name in ('mobile-tasks/SKILL.md',
                     'mobile-tasks/references/features.md'):
            text = (CANONICAL / name).read_text().lower()
            self.assertIn('approval does not override', text)
            self.assertIn('included-only', text)
            self.assertIn('no-commerce', text)

    def test_entrypoint_routes_device_goals_to_tasks(self):
        text = (CANONICAL / 'mobile-tasks/SKILL.md').read_text().lower()
        for term in ('run_task', 'get_task_status', 'expected output', 'low-level', 'manual', 'references/tasks.md'):
            self.assertIn(term, text)
        self.assertLess(len(text.split()), 475)

    def test_task_reference_is_in_both_remote_test_packages(self):
        for provider in ('claude', 'openai'):
            self.assertIn(REFERENCE, remote.package_contents(provider, 'https://example.com/mcp/openai'))
