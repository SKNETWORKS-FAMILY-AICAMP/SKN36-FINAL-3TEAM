from contextlib import nullcontext
from unittest.mock import MagicMock, patch

from django.test import override_settings

from accounts.models import AdminLog
from accounts.test_admin import AdminTestCase
from accounts.test_login import FAST_HASH

from . import catalog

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

        self.assertEqual(
            set(AdminLog.objects.filter(target_type="motion", target_id="mat-001")
                .values_list("action", flat=True)),
            {"content_create", "content_update"},
        )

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
        self.assertFalse(AdminLog.objects.filter(target_type="motion").exists())

    def test_rejects_publishing_without_video_and_rolls_back(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        session = MagicMock()
        tx = session.begin_transaction.return_value.__enter__.return_value
        tx.run.return_value.single.return_value = {"item": {"videoPublished": True, "videoUrl": ""}}
        with patch.object(catalog, "catalog_session", return_value=nullcontext(session)):
            response = self.browser.send("patch", f"{URL}/mat-001", {"videoPublished": True})
        self.assertEqual(response.status_code, 400)
        tx.commit.assert_not_called()
        self.assertFalse(AdminLog.objects.filter(target_type="motion").exists())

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
        self.assertEqual(AdminLog.objects.filter(target_type="motion", action="content_update").count(), 1)

    @override_settings(NEO4J_URI="")
    def test_unconfigured_catalog_returns_503(self):
        self.assertEqual(self.browser.enter(self.key).status_code, 200)
        self.assertError(self.browser.get(URL), 503, "TEMPORARILY_UNAVAILABLE")
