"""Read-only health probe: exercise actual HTTP status, headers and failure cases."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_release_health as health

SHA = "a" * 40


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-TraceAI-Contract", "0.4.2")
        self.send_header("X-TraceAI-Revision", SHA)
        self.send_header("Server-Timing", "traceai_app;dur=2.500000")
        if self.server.status == 302:
            self.send_header("Location", "/other")
        self.end_headers()
        self.wfile.write(json.dumps(self.server.payload).encode())

    def log_message(self, *args):
        pass


class ReleaseHealthTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.status = 200
        self.server.payload = health.HEALTHY
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_healthy_with_verified_revision_and_timing(self):
        result = health.collect(self.url, 2, 0, 2, "0.4.2", SHA)
        self.assertTrue(result["summary"]["releaseIdentityVerified"])
        self.assertEqual(result["summary"]["passed"], 2)
        self.assertEqual(result["summary"]["applicationP95Ms"], 2.5)

    def test_unhealthy_response_is_not_a_pass(self):
        self.server.status = 503
        self.server.payload = health.UNHEALTHY
        sample = health.probe(self.url, 2)
        self.assertEqual(sample["httpStatus"], 503)
        self.assertFalse(health.successful(sample, "0.4.2"))

    def test_revision_mismatch(self):
        result = health.collect(self.url, 1, 0, 2, "0.4.2", "b" * 40)
        self.assertFalse(result["summary"]["passedAll"])

    def test_malformed_shape_does_not_retain_sensitive_content(self):
        self.server.payload = {"unexpected": "sensitive-canary"}
        sample = health.probe(self.url, 2)
        self.assertIsNone(sample["health"])
        self.assertNotIn("sensitive-canary", json.dumps(sample))

    def test_redirect_is_not_followed(self):
        self.server.status = 302
        sample = health.probe(self.url, 2)
        self.assertEqual(sample["httpStatus"], 302)
        self.assertFalse(health.successful(sample, "0.4.2"))

    def test_rejects_credentials_and_plaintext_external_target(self):
        for target in ("https://secret@host.example", "http://host.example", self.url + "/health"):
            with self.assertRaises(ValueError):
                health.origin(target)

    def test_mixed_revisions_fail_summary(self):
        sample = health.probe(self.url, 2)
        with patch.object(health, "probe", side_effect=[sample, {**sample, "revision": "b" * 40}]):
            result = health.collect(self.url, 2, 0, 2, "0.4.2")
        self.assertFalse(result["summary"]["passedAll"])
