import datetime
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from gunicorn.config import Config

from monitor import is_server_error

HERE = Path(__file__).parent
BACKEND = HERE.parents[2] / "backend"


class AccessLogTests(unittest.TestCase):
    """503이 정상인지는 Django의 설정을 아는 이 파일이 표시하고, monitor.py가 그 표시를 읽는다."""

    @classmethod
    def setUpClass(cls):
        cls.conf = runpy.run_path(str(HERE / "gunicorn.conf.py"))
        if not settings.configured:
            settings.configure()

    def counted(self, path, status=503, neo4j=("", "", ""), chat=False):
        logger = self.conf["AccessLogger"](Config())
        environ = {"REQUEST_METHOD": "GET", "RAW_URI": path, "PATH_INFO": path, "SERVER_PROTOCOL": "HTTP/1.1"}
        response = SimpleNamespace(status=f"{status} X", sent=0, headers=[])
        request = SimpleNamespace(headers=[])
        values = dict(zip(["NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD"], neo4j), MEMBER_CHAT_RETRIEVAL=chat)
        with patch.object(sys, "path", [str(BACKEND), *sys.path]), patch.multiple(settings, create=True, **values):
            atoms = logger.atoms(response, request, environ, datetime.timedelta(milliseconds=3))
        return is_server_error(self.conf["access_log_format"] % atoms)

    def test_only_a_service_that_is_not_set_up_is_expected(self):
        ready = ("bolt://db", "user", "password")
        for path in ["/api/v1/contents", "/api/v1/contents/reformer-001", "/api/v1/admin/contents"]:
            with self.subTest(path=path):
                self.assertFalse(self.counted(path))
                self.assertTrue(self.counted(path, neo4j=ready))  # 연결한 뒤에는 Neo4j의 장애다.
                self.assertTrue(self.counted(path, neo4j=("bolt://db", "", "")))  # 값을 빠뜨린 것도 장애다.
                self.assertTrue(self.counted(path, status=500))
        self.assertFalse(self.counted("/api/v1/chat", neo4j=ready))
        self.assertTrue(self.counted("/api/v1/chat", chat=True))
        for path in ["/api/v1/me/dashboard", "/api/v1/contentsx", "/api/v1/consents/current", "/x (not set up)"]:
            self.assertTrue(self.counted(path))

    def test_unknown_reason_is_an_error_and_the_line_is_still_written(self):
        with patch.dict(sys.modules, {"contents.member_catalog": None}):
            self.assertTrue(self.counted("/api/v1/contents"))

    def test_django_still_has_the_names(self):
        text = (BACKEND / "config/settings.py").read_text("utf-8")
        for name in ["NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "MEMBER_CHAT_RETRIEVAL"]:
            self.assertIn(f"\n{name} = ", text)


if __name__ == "__main__":
    unittest.main()
