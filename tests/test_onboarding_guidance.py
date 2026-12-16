"""Package READMEs document their host connection setup."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class OnboardingGuidanceTests(unittest.TestCase):
    def test_host_setup_remains_in_package_readmes(self):
        endpoints = {'claude': '/api/mcp/claude', 'openai': '/api/mcp/openai',
                     'cursor': '/api/mcp/cursor', 'openclaw': '/api/mcp/openclaw'}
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
