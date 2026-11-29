import http.client
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import Handler


class AppTests(unittest.TestCase):
    def test_routes(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        for path, status in [('/', 200), ('/health', 200), ('/missing', 404)]:
            with self.subTest(path=path):
                conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=2)
                try:
                    conn.request('GET', path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    response.read()
                finally:
                    conn.close()
