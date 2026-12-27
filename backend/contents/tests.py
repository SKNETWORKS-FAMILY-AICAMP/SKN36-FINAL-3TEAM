"""콘텐츠 목록·상세 응답과 접근 권한."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from accounts import consents
from accounts.test_consents import add_version


CONTENTS_URL = "/api/v1/contents"
FOOTWORK_URL = f"{CONTENTS_URL}/reformer-001"


@override_settings(DEBUG=True)
class ContentApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        cls.member = get_user_model().objects.create_user(
            "UP-TEST-001", member_type="student"
        )
        consents.save_consents(
            cls.member, "en", {kind: "v1" for kind in consents.Kind.values}
        )
        cls.member_without_consent = get_user_model().objects.create_user(
            "UP-TEST-002", member_type="student"
        )

    def test_list_returns_footwork(self):
        self.client.force_login(self.member)
        response = self.client.get(CONTENTS_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "items": [
                    {
                        "motionId": "reformer-001",
                        "name": "Footwork (Parallel Heels)",
                        "apparatus": "reformer",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "total": 1,
            },
        )

    def test_keyword_search_filters_before_pagination(self):
        self.client.force_login(self.member)
        for keyword, total in (("  PARALLEL  ", 1), ("reformer-001", 1), ("missing", 0)):
            with self.subTest(keyword=keyword):
                response = self.client.get(CONTENTS_URL, {"q": keyword})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["total"], total)
                self.assertEqual(
                    [item["motionId"] for item in response.json()["items"]],
                    ["reformer-001"] if total else [],
                )

    def test_detail_returns_same_motion_without_video(self):
        self.client.force_login(self.member)
        response = self.client.get(FOOTWORK_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "motionId": "reformer-001",
                "name": "Footwork (Parallel Heels)",
                "apparatus": "reformer",
                "videoUrl": None,
            },
        )

    def test_unknown_motion_is_not_found(self):
        self.client.force_login(self.member)
        response = self.client.get(f"{CONTENTS_URL}/reformer-999")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "NOT_FOUND")

    def test_login_is_required(self):
        self.assert_access_error(401, "AUTH_REQUIRED")

    def test_consent_is_required(self):
        self.client.force_login(self.member_without_consent)
        self.assert_access_error(403, "CONSENT_REQUIRED")

    def assert_access_error(self, status, code):
        for path in (CONTENTS_URL, FOOTWORK_URL):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["code"], code)
