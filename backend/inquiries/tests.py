import time

from django.contrib.auth import get_user_model
from django.test import TestCase

from accounts import auth, consents
from accounts.test_consents import add_version

from .models import Inquiry


URL = "/api/v1/me/inquiries"


class MemberInquiryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        cls.member = get_user_model().objects.create_user("UP-INQUIRY-001", member_type="student")
        cls.other = get_user_model().objects.create_user("UP-INQUIRY-002", member_type="student")
        consents.save_consents(
            cls.member, "en", {kind: "v1" for kind in consents.Kind.values}
        )

    def sign_in(self):
        self.client.force_login(self.member)
        session = self.client.session
        session[auth.LOGIN_AT] = time.time()
        session.save()

    def test_member_can_create_and_list_only_own_inquiries(self):
        self.sign_in()
        Inquiry.objects.create(user=self.other, body="Other member inquiry")
        created = self.client.post(URL, {"body": "  My inquiry  "}, content_type="application/json")
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()["body"], "My inquiry")
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["items"], [created.json()])

    def test_blank_inquiry_is_rejected(self):
        self.sign_in()
        response = self.client.post(URL, {"body": "  "}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Inquiry.objects.exists())

    def test_sign_in_is_required(self):
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.assertEqual(
            self.client.post(URL, {"body": "Test"}, content_type="application/json").status_code,
            401,
        )
