"""check.py의 시험. 이 컴퓨터에 띄운 가짜 서버만 쓴다."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import check

CSRF = "/api/v1/auth/csrf"
CONSENTS = "/api/v1/consents/current?language=en"
JSON = {"Content-Type": "application/json"}
ITEMS = [{"kind": kind, "version": "v1", "language": "en", "content": "text"} for kind in ("terms", "privacy")]
ENV = {"ALLOWED_HOSTS": "app.example.com", "POSTGRES_HOST": "db.example.com"}


class FakeServer(BaseHTTPRequestHandler):
    answers = {}

    def do_GET(self):
        status, headers, body = self.answers.get(self.path, (200, {"Content-Type": "text/html"}, "<html></html>"))
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class CheckTests(unittest.TestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), FakeServer)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for change in (
            patch.object(check, "SERVER", f"http://127.0.0.1:{server.server_port}"),
            patch.dict(check.os.environ, ENV),
        ):
            change.start()
            self.addCleanup(change.stop)
        FakeServer.answers = {
            "/healthz": (200, {}, "ok"),
            CSRF: (204, {"Set-Cookie": "csrftoken=x; Path=/"}, ""),
            CONSENTS: (200, JSON, json.dumps({"items": ITEMS})),
        }

    def test_passes(self):
        check.check_server()
        check.check_api()

    def test_redirects_are_not_followed(self):
        moved = (302, {"Location": "/login.html"}, "")
        for path, run in [("/healthz", check.check_server), (CSRF, check.check_api), (CONSENTS, check.check_api)]:
            with self.subTest(path), patch.dict(FakeServer.answers, {path: moved}):
                with self.assertRaisesRegex(AssertionError, "answered 302"):
                    run()

    def test_api_needs_json_with_every_field(self):
        missing = [{**ITEMS[0], "content": ""}, ITEMS[1]]
        for label, headers, body in [
            ("HTML", {"Content-Type": "text/html"}, "<html></html>"),
            ("HTML인데 JSON이라고 적음", JSON, "<html></html>"),
            ("목록이 아님", JSON, "[]"),
            ("items가 없음", JSON, "{}"),
            ("필드가 없음", JSON, json.dumps({"items": [{"kind": "terms"}, {"kind": "privacy"}]})),
            ("내용이 비어 있음", JSON, json.dumps({"items": missing})),
            ("개인정보 문구가 없음", JSON, json.dumps({"items": ITEMS[:1]})),
        ]:
            with self.subTest(label), patch.dict(FakeServer.answers, {CONSENTS: (200, headers, body)}):
                with self.assertRaises(AssertionError):
                    check.check_api()

    def test_empty_consent_text_is_not_a_failure(self):
        for message, error in [("Consent text is missing.", check.NotReady), ("Something else", AssertionError)]:
            answer = (503, JSON, json.dumps({"error": {"message": message}}))
            with self.subTest(message), patch.dict(FakeServer.answers, {CONSENTS: answer}):
                with self.assertRaises(error):
                    check.check_api()

    def test_csrf_needs_its_cookie(self):
        with patch.dict(FakeServer.answers, {CSRF: (204, {}, "")}), self.assertRaises(AssertionError):
            check.check_api()


if __name__ == "__main__":
    unittest.main()
