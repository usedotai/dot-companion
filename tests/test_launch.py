import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from types import SimpleNamespace
import unittest
from urllib.parse import parse_qs, urlparse
from companion.launch import reserve


class LaunchTests(unittest.TestCase):
    def test_reserves_loopback(self):
        sock = reserve(SimpleNamespace(data={}), 0)
        self.addCleanup(sock.close)
        self.assertEqual(sock.getsockname()[0], '127.0.0.1')

    def check_existing(self, correct):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append(dict(self.headers))
                nonce = parse_qs(urlparse(self.path).query)['nonce'][0]
                proof = hmac.new(b'local-fixture-token' if correct else b'unrelated', nonce.encode(), hashlib.sha256).hexdigest()
                self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({'proof':proof}).encode())
            def log_message(self, *args): pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            config = SimpleNamespace(data={'local_token':'local-fixture-token'})
            if correct: self.assertIsNone(reserve(config, server.server_port, True))
            else:
                with self.assertRaisesRegex(ValueError, 'already in use'): reserve(config, server.server_port, True)
            self.assertTrue(received)
            self.assertTrue(all('Authorization' not in headers for headers in received))
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=3)

    def test_reopen_requires_same_instance_proof(self): self.check_existing(True)
    def test_unrelated_server_does_not_receive_token(self): self.check_existing(False)


if __name__ == '__main__': unittest.main()
