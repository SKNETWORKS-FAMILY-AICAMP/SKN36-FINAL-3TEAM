from accounts import consents
from accounts.models import AdminLog
from accounts.test_admin import AdminBrowser, AdminTestCase
from accounts.test_consents import add_version
from accounts.test_login import FAST_HASH

from .models import Faq


URL = "/admin/faqs"


@FAST_HASH
class AdminFaqTests(AdminTestCase):
    def test_admin_saves_localized_faq_visible_to_member(self):
        for kind in ("terms", "privacy"):
            add_version(kind, days=-400)
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        member = self.client
        member.force_login(self.user)
        self.assertEqual(member.get("/api/v1" + URL).status_code, 401)

        admin = AdminBrowser()
        self.assertEqual(admin.enter(self.key).status_code, 200)
        created = admin.send("post", URL, {
            "question_en": "Where are the lessons?",
            "answer_en": "Open Contents.",
            "question_ko": "수업은 어디에 있나요?",
            "answer_ko": "콘텐츠를 열어 주세요.",
        })
        self.assertEqual(created.status_code, 201, created.content)
        faq_id = created.json()["id"]
        self.assertEqual(admin.get(URL).json()["items"][0]["id"], faq_id)

        invalid = admin.send("patch", f"{URL}/{faq_id}", {"question_ko": ""})
        self.assertEqual(invalid.status_code, 400)
        self.assertTrue(Faq.objects.get(pk=faq_id).question_ko)

        updated = admin.send("patch", f"{URL}/{faq_id}", {
            "question_zh": "课程在哪里？",
            "answer_zh": "打开内容页面。",
        })
        self.assertEqual(updated.status_code, 200, updated.content)
        for language, answer in (
            ("en", "Open Contents."), ("ko", "콘텐츠를 열어 주세요."), ("zh", "打开内容页面。"),
        ):
            with self.subTest(language=language):
                response = member.get(f"/api/v1/faqs?language={language}")
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response.json()["items"][0]["answer"], answer)
        self.assertEqual(
            set(AdminLog.objects.filter(target_type="faq", target_id=faq_id)
                .values_list("action", flat=True)),
            {"faq_create", "faq_update"},
        )

    def test_password_alone_cannot_create_faq(self):
        self.assertEqual(self.browser.sign_in().status_code, 200)
        denied = self.browser.send("post", URL, {"question_en": "Q", "answer_en": "A"})
        self.assertError(denied, 403, "OTP_REQUIRED")
        self.assertFalse(Faq.objects.exists())
