from contextlib import contextmanager, nullcontext
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.db import DatabaseError, IntegrityError, OperationalError, connection, transaction
from django.test import override_settings
from neo4j.exceptions import ServiceUnavailable

from accounts import admin_auth, admin_log
from accounts.models import AdminLog
from accounts.test_admin import AdminTestCase
from accounts.test_login import FAST_HASH

from . import admin_catalog, catalog

URL = "/admin/contents"
SAMPLE = {"motionId": "mat-001", "name": "Sample Mat", "apparatus": "mat"}


@FAST_HASH
class AdminCatalogTests(AdminTestCase):
    def test_create_and_patch_log_stable_motion_id(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        session = MagicMock()
        tx = session.begin_transaction.return_value.__enter__.return_value
        with patch.object(catalog, "catalog_session", return_value=nullcontext(session)):
            tx.run.return_value.single.return_value = {"item": SAMPLE}
            created = self.browser.send("post", URL, SAMPLE)
            self.assertEqual(created.status_code, 201, created.content)
            self.assertEqual(created.json()["motionId"], "mat-001")
            expected = {key: value for key, value in SAMPLE.items() if key != "motionId"}
            expected.update(
                textbookTitle="", textbookEdition="", cueing="", videoUrl="", captionsUrl="",
                englishScript="", published=False, videoPublished=False,
                sourcePublished=False, sourcePageStart=None, sourcePageEnd=None,
            )
            tx.run.assert_called_once_with(catalog.CREATE_CONTENT, motion_id="mat-001", fields=expected)
            tx.run.reset_mock()

            response = self.browser.send("patch", f"{URL}/mat-001", {"motionId": "mat-002"})
            self.assertEqual(response.status_code, 400)
            tx.run.assert_not_called()

            tx.run.return_value.single.return_value = {"item": {**SAMPLE, "name": "New name"}}
            updated = self.browser.send("patch", f"{URL}/mat-001", {"name": "New name"})
            self.assertEqual(updated.status_code, 200, updated.content)
            self.assertEqual(updated.json()["motionId"], "mat-001")
            tx.run.assert_called_once_with(
                catalog.UPDATE_CONTENT, motion_id="mat-001", fields={"name": "New name"}
            )

        rows = AdminLog.objects.filter(target_type="motion", target_id="mat-001").order_by("pk")
        self.assertEqual(
            list(rows.values_list("action", "result")),
            [(action, result) for action in ("content_create", "content_update")
             for result in ("started", "success")],
        )
        ids = list(rows.values_list("operation_id", flat=True))
        self.assertEqual((ids[0], ids[2], len(set(ids))), (ids[1], ids[3], 2))

    def test_required_fields_duplicate_and_missing_id(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        session = MagicMock()
        tx = session.begin_transaction.return_value.__enter__.return_value
        tx.run.return_value.single.return_value = None
        with patch.object(catalog, "catalog_session", return_value=nullcontext(session)):
            self.assertEqual(self.browser.send("post", URL, {"motionId": "mat-001"}).status_code, 400)
            tx.run.assert_not_called()
            duplicate = self.browser.send("post", URL, SAMPLE)
            self.assertError(duplicate, 409, "CONTENT_ID_EXISTS")
            missing = self.browser.send("patch", f"{URL}/mat-001", {"name": "New name"})
            self.assertEqual(missing.status_code, 404)
        tx.commit.assert_not_called()
        self.assertEqual(self.results(), ["started", "failed"] * 2)

    def test_rejects_publishing_without_video_and_rolls_back(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        session = MagicMock()
        tx = session.begin_transaction.return_value.__enter__.return_value
        tx.run.return_value.single.return_value = {"item": {"videoPublished": True, "videoUrl": ""}}
        with patch.object(catalog, "catalog_session", return_value=nullcontext(session)):
            response = self.browser.send("patch", f"{URL}/mat-001", {"videoPublished": True})
        self.assertEqual(response.status_code, 400)
        tx.commit.assert_not_called()
        self.assertEqual(self.results(), ["started", "failed"])

    def test_patch_validates_source_using_the_saved_fields(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        session = MagicMock()
        tx = session.begin_transaction.return_value.__enter__.return_value
        source = {
            **SAMPLE, "textbookTitle": "Synthetic notes", "textbookEdition": "Demo",
            "sourcePageStart": 7, "sourcePageEnd": 7, "sourcePublished": True,
        }
        cases = (
            ({"sourcePublished": True}, {"textbookEdition": ""}, 400),
            ({"sourcePageEnd": 6}, {"sourcePageEnd": 6}, 400),
            ({"sourcePageEnd": None}, {"sourcePageEnd": None}, 400),
            ({"sourcePublished": True}, {}, 200),
        )
        with patch.object(catalog, "catalog_session", return_value=nullcontext(session)):
            for fields, result, status in cases:
                with self.subTest(fields=fields, status=status):
                    tx.reset_mock()
                    tx.run.return_value.single.return_value = {"item": {**source, **result}}
                    response = self.browser.send("patch", f"{URL}/mat-001", fields)
                    self.assertEqual(response.status_code, status, response.content)
                    tx.run.assert_called_once_with(catalog.UPDATE_CONTENT, motion_id="mat-001", fields=fields)
                    self.assertEqual(tx.commit.call_count, int(status == 200))
        self.assertEqual(AdminLog.objects.filter(target_type="motion", action="content_update", result="success").count(), 1)

    def results(self):
        return list(AdminLog.objects.filter(target_type="motion").order_by("pk").values_list("result", flat=True))

    def save_with(self, session):
        with patch.object(catalog, "catalog_session", return_value=nullcontext(session)):
            return self.browser.send("post", URL, SAMPLE)

    def mock_session(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        session = MagicMock()
        tx = session.begin_transaction.return_value.__enter__.return_value
        tx.run.return_value.single.return_value = {"item": SAMPLE}
        return session, tx

    def test_nothing_changes_when_the_start_record_fails(self):
        session, tx = self.mock_session()
        self.browser.client.raise_request_exception = False
        with patch.object(admin_log, "write", side_effect=DatabaseError):
            self.assertEqual(self.save_with(session).status_code, 500)
        session.begin_transaction.assert_not_called()

    def test_commit_error_is_recorded_as_unknown(self):
        session, tx = self.mock_session()
        tx.commit.side_effect = ServiceUnavailable("lost")
        with self.assertLogs("contents.admin_catalog", level="WARNING"):
            response = self.save_with(session)
        self.assertError(response, 503, "TEMPORARILY_UNAVAILABLE", {"save": "unconfirmed"})
        self.assertEqual(self.results(), ["started", "unknown"])

    def test_success_is_recorded_again_when_the_first_record_was_rolled_back(self):
        """Neo4j를 확정한 뒤 PostgreSQL이 실패한 경우"""
        session, tx = self.mock_session()
        self.browser.client.raise_request_exception = False

        def fail_after_commit():
            connection.set_rollback(True)

        tx.commit.side_effect = fail_after_commit
        with patch.object(admin_catalog.ContentChange, "finishing", autospec=True) as finishing:
            finishing.side_effect = lambda change: nullcontext()
            self.save_with(session)
        change = finishing.call_args.args[0]
        self.assertEqual(change.result, "success")

        change.result = AdminLog.Result.SUCCESS
        with self.assertRaises(DatabaseError), change.finishing():
            raise DatabaseError("commit failed")
        self.assertEqual(self.results(), ["started", "success"])

    def test_rows_are_not_repeated_when_a_postgres_commit_answer_is_lost(self):
        """PostgreSQL은 커밋했는데 답만 못 받은 경우. 첫 번째 커밋은 시작 기록, 두 번째는 결과 기록이다."""
        lock_request = admin_auth.lock_request
        self.browser.client.raise_request_exception = False
        session, tx = self.mock_session()
        for lost, expected in ((1, ["started", "failed"]), (2, ["started", "success"])):
            with self.subTest(lost=lost):
                before = len(self.results())
                calls = []

                @contextmanager
                def lose_answer(view):
                    with lock_request(view):
                        yield
                    calls.append(view)
                    if len(calls) == lost:
                        raise OperationalError("commit answer lost")

                with patch.object(admin_auth, "lock_request", lose_answer):
                    self.assertEqual(self.save_with(session).status_code, 500)
                self.assertEqual(self.results()[before:], expected)

    def test_database_allows_one_start_and_one_result_per_operation(self):
        operation = uuid4()

        def write(result, operation_id=operation):
            with transaction.atomic():
                admin_log.write("content_update", result=result, operation_id=operation_id)

        write("started")
        write("success")
        for result in ("started", "success", "failed", "unknown"):
            with self.subTest(result=result), self.assertRaises(IntegrityError):
                write(result)
        write("started", uuid4())
        for result in ("started", "success", "success"):  # 작업 ID가 없는 기록은 제한하지 않는다.
            write(result, None)

    def test_original_error_stays_when_the_result_cannot_be_recorded(self):
        session, tx = self.mock_session()
        write = admin_log.write

        def fail_result(action, **options):
            if options.get("result") != "started":
                raise DatabaseError
            write(action, **options)

        tx.run.return_value.single.return_value = None
        with (
            patch.object(admin_log, "write", side_effect=fail_result),
            self.assertLogs("contents.admin_catalog", level="ERROR"),
        ):
            self.assertError(self.save_with(session), 409, "CONTENT_ID_EXISTS")
        self.assertEqual(self.results(), ["started"])

    @override_settings(NEO4J_URI="")
    def test_unconfigured_catalog_returns_503(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        self.assertError(self.browser.get(URL), 503, "TEMPORARILY_UNAVAILABLE")
