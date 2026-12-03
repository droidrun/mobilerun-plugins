"""Onboarding stays portable; package READMEs keep their host connection setup."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class OnboardingGuidanceTests(unittest.TestCase):
    def test_first_device_guidance_distinguishes_connection_and_auth_modes(self):
        text = (ROOT / 'vendor/mobilerun-skills/mcp/skills/onboarding/SKILL.md').read_text()
        for phrase in ('## First useful run', 'mobile-tasks', 'Android cloud phone',
                       'device_slot', 'iOS', '402', 'ready',
                       'A successful empty list means **connected**, but this connection returned no devices',
                       'device inventory and live connectivity are unverified',
                       'Do not treat that as an empty inventory',
                       'Hosted OAuth', 'Local authenticated bridge', 'Temporary remote test bridge',
                       'Do not prescribe browser sign-in'):
            self.assertIn(phrase, text)
        for phrase in ('workflow-automation', 'testing-billing', 'evidence gap', 'billing unconfirmed',
                       'universally billing-free', 'consult current docs', '<!-- begin shared'):
            self.assertNotIn(phrase, text.lower())

    def test_host_setup_remains_in_package_readmes(self):
        endpoints = {'claude': '/api/mcp/claude', 'openai': '/api/mcp/openai',
                     'cursor': '/api/mcp/cursor', 'openclaw': '/api/mcp'}
        for provider, endpoint in endpoints.items():
            with self.subTest(provider=provider):
                text = (ROOT / f'plugins/{provider}/README.md').read_text()
                self.assertIn('https://cloud.mobilerun.ai' + endpoint, text)
                self.assertIn('browser', text.lower())

    def test_local_readme_routes_auth_errors_to_the_bridge_not_browser_oauth(self):
        text = (ROOT / 'plugins/test-plugin/README.md').read_text()
        self.assertIn('http://localhost:8080/mcp/openai', text)
        self.assertIn('stdio', text)
        self.assertNotIn('https://cloud.mobilerun.ai/api/mcp', text)
        self.assertIn('not browser OAuth', text)
