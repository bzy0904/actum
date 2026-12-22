import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import CORS_ALLOWED_ORIGINS
from app.main import app


class CorsTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.origin = CORS_ALLOWED_ORIGINS[0]
        guard = patch('pymysql.connect', side_effect=AssertionError('No real database'))
        guard.start()
        self.addCleanup(guard.stop)

    def preflight(self, method, origin=None, headers='Content-Type, If-Match'):
        return self.client.options('/api/v1/todos/example', headers={
            'Origin': origin or self.origin,
            'Access-Control-Request-Method': method,
            'Access-Control-Request-Headers': headers,
        })

    def test_existing_methods_and_delete(self):
        for method in ('GET', 'POST', 'PATCH', 'DELETE', 'OPTIONS'):
            with self.subTest(method=method):
                response = self.preflight(method)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['access-control-allow-origin'], self.origin)
                self.assertEqual(response.headers['access-control-allow-credentials'], 'true')
                self.assertIn(method, response.headers['access-control-allow-methods'])

    def test_untrusted_origin_rejected(self):
        response = self.preflight('DELETE', 'https://untrusted.invalid')
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('access-control-allow-origin', response.headers)

    def test_unneeded_method_rejected(self):
        self.assertEqual(self.preflight('PUT').status_code, 400)

    def test_unneeded_header_rejected(self):
        self.assertEqual(self.preflight('DELETE', headers='X-Unapproved').status_code, 400)

    def test_existing_headers_allowed(self):
        self.assertEqual(self.preflight('POST', headers='Content-Type, Idempotency-Key, If-Match, X-Request-ID').status_code, 200)

    def test_actual_get_keeps_cors(self):
        response = self.client.get('/api/v1/health', headers={'Origin': self.origin})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['access-control-allow-origin'], self.origin)
