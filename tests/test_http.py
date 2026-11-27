import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from app import Handler


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        result = (response.status, dict(response.getheaders()), response.read())
        connection.close()
        return result

    def test_home_served_with_csp(self):
        status, headers, body = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn('Content-Security-Policy', headers)
        self.assertIn(b'RepoReady', body)

    def test_demo_available_without_network(self):
        status, _, body = self.request('GET', '/api/demo')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['repository']['source'], 'demo')

    def test_health(self):
        status, _, body = self.request('GET', '/api/health')
        self.assertEqual(status, 200)
        self.assertIn('aiEnabled', json.loads(body))

    def test_host_rebinding_rejected(self):
        status, _, _ = self.request('GET', '/api/health', headers={'Host': 'attacker.example'})
        self.assertEqual(status, 403)

    def test_cross_origin_rejected(self):
        status, _, _ = self.request('POST', '/api/scan', '{}', {'Content-Type': 'application/json', 'Origin': 'https://attacker.example'})
        self.assertEqual(status, 403)

    def test_non_json_rejected(self):
        status, _, _ = self.request('POST', '/api/scan', '{}', {'Content-Type': 'text/plain'})
        self.assertEqual(status, 415)

    def test_array_payload_rejected(self):
        status, _, _ = self.request('POST', '/api/scan', '[]', {'Content-Type': 'application/json'})
        self.assertEqual(status, 400)

    def test_oversized_body_rejected(self):
        status, _, _ = self.request('POST', '/api/scan', 'a' * 4097, {'Content-Type': 'application/json'})
        self.assertEqual(status, 413)

    def test_invalid_repository_rejected_before_network(self):
        status, _, body = self.request('POST', '/api/scan', json.dumps({'url': 'http://localhost/internal'}), {'Content-Type': 'application/json'})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)['code'], 'invalid_url')

    def test_static_traversal_rejected(self):
        status, _, _ = self.request('GET', '/%2e%2e/app.py')
        self.assertEqual(status, 404)

    def test_unknown_route(self):
        status, _, _ = self.request('GET', '/api/unknown')
        self.assertEqual(status, 404)
