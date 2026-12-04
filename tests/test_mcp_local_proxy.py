"""Exercise the local MCP proxy against a loopback fake upstream."""
import http.client
import http.server
from pathlib import Path
import select
import shutil
import subprocess
import threading
import unittest

PROXY = Path(__file__).resolve().parents[1] / 'testing/mcp/local-proxy.cjs'
NODE = shutil.which('node')
START_PROXY = """
const crypto = require('node:crypto');
const { writeSync } = require('node:fs');
const compare = crypto.timingSafeEqual;
crypto.timingSafeEqual = (candidate, expected) => {
    const equal = compare(candidate, expected);
    writeSync(1, equal ? 'match\\n' : 'mismatch\\n');
    return equal;
};
const server = require(process.argv[1]);
server.once('listening', () => console.log(server.address().port));
"""


@unittest.skipUnless(NODE, 'Node.js is not installed')
class LocalProxyTests(unittest.TestCase):
    def test_proxy_forwards_only_exact_provider_routes_with_private_token(self):
        token = 'a' * 64
        calls = []

        class Upstream(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append((self.path, self.headers.get('x-mobilerun-cloud-api-key')))
                self.send_response_only(204)
                self.end_headers()

        with http.server.HTTPServer(('127.0.0.1', 0), Upstream) as upstream:
            thread = threading.Thread(target=upstream.serve_forever, kwargs={'poll_interval': .01})
            thread.start()
            try:
                with subprocess.Popen(
                    [NODE, '-e', START_PROXY, str(PROXY)],
                    env={'MOBILERUN_LOCAL_MCP_PORT': str(upstream.server_port),
                         'MOBILERUN_LOCAL_PROXY_PORT': '0', 'MOBILERUN_CHATGPT_PATH_TOKEN': token,
                         'MOBILERUN_API_KEY': 'fake-proxy-key'},
                    stdout=subprocess.PIPE, text=True,
                ) as proxy:
                    try:
                        self.assertTrue(select.select([proxy.stdout], [], [], 5)[0], 'Proxy did not start')
                        listening_port = proxy.stdout.readline().strip()
                        self.assertTrue(listening_port.isdecimal(), 'Proxy exited before listening')
                        cases = [(f'/{token}/mcp/claude', 204), (f'/{token}/mcp/openai', 204),
                                 ('/mcp/openai', 404), ('/' + 'b' * 64 + '/mcp/openai', 404),
                                 (f'/{token}/mcp', 404), (f'/{token}/mcp/cursor', 404),
                                 (f'/{token}/health', 404), (f'/{token}/mcp/openai/', 404),
                                 (f'/{token}/mcp/openai?extra=1', 404), (f'/{token}/mcp/../mcp/openai', 404),
                                 (f'/{token}/mcp/%2e%2e/mcp/openai', 404), (f'/{token}/mcp/%6fpenai', 404),
                                 (f'/{token}/mcp%2fclaude', 404)]
                        connection = http.client.HTTPConnection('127.0.0.1', int(listening_port), timeout=3)
                        try:
                            for path, status in cases:
                                with self.subTest(path=path):
                                    headers = {'x-mobilerun-cloud-api-key': 'fake-client-key'} if path.endswith('/claude') else {}
                                    connection.request('POST', path, body=b'{}', headers=headers)
                                    response = connection.getresponse()
                                    response.read()
                                    self.assertEqual(response.status, status)
                        finally:
                            connection.close()
                        self.assertEqual(calls, [('/mcp/claude', 'fake-proxy-key'), ('/mcp/openai', 'fake-proxy-key')])
                    finally:
                        proxy.kill()
                        proxy.wait(timeout=5)
                    self.assertEqual(set(proxy.stdout.read().splitlines()), {'match', 'mismatch'})
            finally:
                upstream.shutdown()
                thread.join(timeout=5)
