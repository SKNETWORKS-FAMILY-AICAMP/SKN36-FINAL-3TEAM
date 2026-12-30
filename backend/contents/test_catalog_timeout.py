import asyncio
import socket
import threading
import time
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

from django.test import SimpleTestCase, override_settings

from accounts import admin_auth
from accounts.models import AdminLog
from accounts.test_admin import AdminTestCase
from accounts.test_login import FAST_HASH
from config.api import ApiError

from . import catalog

NEO4J = {"NEO4J_USER": "neo4j", "NEO4J_PASSWORD": "test-only"}
SAMPLE = {"motionId": "mat-001", "name": "Sample Mat", "apparatus": "mat"}


@contextmanager
def silent_server():
    """연결은 받지만 아무 답도 하지 않는 서버. 멈춘 Neo4j와 같다."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        with override_settings(NEO4J_URI=f"bolt://127.0.0.1:{server.getsockname()[1]}", **NEO4J):
            yield


class CatalogTimeoutTests(SimpleTestCase):
    def test_silent_neo4j_ends_with_503(self):
        with (
            silent_server(),
            patch.object(catalog, "CONNECT_SECONDS", 0.3),
            self.assertLogs("contents.catalog", level="WARNING"),
            self.assertRaises(ApiError) as caught,
        ):
            started = time.monotonic()
            catalog.list_content(1, 20)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertLess(time.monotonic() - started, 5)

    @override_settings(NEO4J_URI="bolt://127.0.0.1:1", **NEO4J)
    def test_waiting_for_an_answer_is_cancelled_when_time_is_up(self):
        """연결한 뒤에 멈추면 기다리던 작업을 취소하고, 다른 스레드를 만들지 않는다."""
        cancelled = []

        async def never(*args, **kwargs):
            try:
                await asyncio.sleep(30)
            finally:
                cancelled.append(True)

        threads = threading.active_count()
        with patch.object(catalog.AsyncGraphDatabase, "driver") as driver:
            session = driver.return_value.session.return_value
            session.run = never
            session.close = AsyncMock()
            driver.return_value.close = AsyncMock()
            with (
                self.assertLogs("contents.catalog", level="WARNING"),
                self.assertRaises(ApiError) as caught,
                catalog.catalog_session(max_seconds=0.05) as opened,
            ):
                opened.run("RETURN 1")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(cancelled, [True])
        session.close.assert_awaited_once()
        driver.return_value.close.assert_awaited_once()
        self.assertEqual(threading.active_count(), threads)


@FAST_HASH
class AdminLockTests(AdminTestCase):
    def test_admin_is_not_locked_while_connecting(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        with (
            silent_server(),
            patch.object(catalog, "CONNECT_SECONDS", 0.3),
            patch.object(admin_auth, "lock_request", wraps=admin_auth.lock_request) as lock,
            self.assertLogs("contents.catalog", level="WARNING"),
        ):
            for method, path in (("post", "/admin/contents"), ("patch", "/admin/contents/mat-001")):
                with self.subTest(method=method):
                    body = SAMPLE if method == "post" else {"name": "New name"}
                    self.assertError(self.browser.send(method, path, body), 503, "TEMPORARILY_UNAVAILABLE")
        self.assertEqual(lock.call_count, 2)  # 시작 기록을 남길 때만 잠그고 연결하기 전에 푼다.
        self.assertEqual(
            list(AdminLog.objects.filter(target_type="motion").order_by("pk").values_list("result", flat=True)),
            ["started", "failed"] * 2,
        )

    def test_revoked_admin_cannot_save(self):
        """연결한 뒤에 관리자를 잠그고 권한을 다시 확인한다."""
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        session = MagicMock()
        tx = session.begin_transaction.return_value.__enter__.return_value

        def revoke(**options):
            self.admin.is_active = False
            self.admin.save(update_fields=["is_active"])
            return session.begin_transaction.return_value

        session.begin_transaction.side_effect = revoke
        with patch.object(catalog, "catalog_session") as opened:
            opened.return_value.__enter__.return_value = session
            opened.return_value.__exit__.return_value = False
            session.begin_transaction.return_value.__exit__.return_value = False
            response = self.browser.send("post", "/admin/contents", SAMPLE)
        self.assertError(response, 401, "AUTH_REQUIRED")
        tx.run.assert_not_called()
        tx.commit.assert_not_called()
