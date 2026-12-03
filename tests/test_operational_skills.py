"""Structural contracts for canonical operational guidance, not live API tests."""
from pathlib import Path
import re
import unittest

CANONICAL = Path(__file__).resolve().parents[1] / 'vendor/mobilerun-skills/mcp/skills'


class OperationalSkillsTests(unittest.TestCase):
    def skill(self, name):
        path = CANONICAL / name / 'SKILL.md'
        self.assertTrue(path.is_file(), f'Missing canonical skill: {path}')
        text = path.read_text()
        self.assertRegex(text, rf'^---\nname: {name}\ndescription: Use when[^\n]+\n---\n')
        self.assertLessEqual(len(text.split()), 1100)
        for banned in ('testing-billing', 'billing unconfirmed', 'billing-free', 'evidence gap', 'risk section'):
            self.assertNotIn(banned, text.lower())
        self.assertNotRegex(text.lower(), r'(fetch|consult|read) (the )?(external |online |current )?docs')
        return (text + ''.join(p.read_text() for p in (path.parent / 'references').glob('*.md'))).lower()

    def assert_terms(self, text, terms):
        for term in terms:
            with self.subTest(term=term):
                self.assertIn(term, text)

    def test_mobile_task_recipe(self):
        text = self.skill('mobile-tasks')
        self.assertNotIn('`create_device`', text)
        self.assert_terms(text, (
            'list_devices', 'get_device', 'list_apps_on_device',
            '**phone creation** in the `account-and-billing` skill', 'continue with the new device id',
            'observe', 'tap', 'run_task', 'maxsteps', 'get_task_status',
            'get_task_summary', 'stop_task', 'screenshot', 'recording', 'credential',
            'terminal', 'duplicate', 'minutes', 'credits', 'reset', 'termination',
            'approval', 'example', 'common', 'schema', 'submitted'))

    def test_mobile_terminal_states_and_summary_fallback(self):
        text = self.skill('mobile-tasks')
        self.assert_terms(text, ('completed', 'failed', 'cancelled', 'where exposed',
                                 'status and output fields'))

    def test_paused_task_handoff_stops_polling_without_resubmission(self):
        text = self.skill('mobile-tasks')
        self.assert_terms(text, ('on `paused`, stop polling', 'last verified status',
                                 'task id', 'user input', 'do not automatically resubmit or resume'))

    def test_device_readiness_has_bounded_handoff_in_both_recipes(self):
        recipes = (CANONICAL / 'onboarding/SKILL.md',
                   CANONICAL / 'mobile-tasks' / 'references' / 'device-controls.md')
        for path in recipes:
            with self.subTest(path=path):
                text = path.read_text().lower()
                self.assert_terms(text, ('5 minutes', '10 calls', '`terminated`',
                                         '`maintenance`', '`unknown`', '`stopped`',
                                         'device id', 'last verified state',
                                         'before the user retries in cloud'))
        onboarding, controls = recipes
        self.assertIn('do not create a replacement without approval', onboarding.read_text().lower())
        self.assertIn('if phone creation is uncertain, inspect existing devices', controls.read_text().lower())

    def test_only_proxy_purchases_use_retry_keys(self):
        for skill in ('onboarding', 'mobile-tasks', 'account-and-billing'):
            with self.subTest(skill=skill):
                self.assertNotIn('clientrequestid', self.skill(skill))
        fleet = self.skill('device-fleet')
        self.assert_terms(fleet, ('check for existing devices before the user retries in cloud',
                                  'if the same authorized purchase needs a retry, reuse the original `clientrequestid`',
                                  'call `connect_buy_proxy({country: "de", type: approvedtype, clientrequestid})`'))

    def test_actual_mobile_call_and_billing_contracts(self):
        text = self.skill('mobile-tasks')
        self.assert_terms(text, ('subscription', 'minute', 'auto', 'deviceid', 'taskid',
                                 'install_requested', 'succeeded', 'nextoffset'))


if __name__ == '__main__':
    unittest.main()
