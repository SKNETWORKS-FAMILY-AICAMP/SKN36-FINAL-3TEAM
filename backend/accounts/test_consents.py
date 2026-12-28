import time
from datetime import timedelta
from io import StringIO
from itertools import chain, repeat
from threading import Thread
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts import consents, deletion
from accounts.checks import check_test_data
from accounts.models import ConsentRecord, ConsentVersion
from config.api import ApiError

User = get_user_model()


def add_version(kind, version="v1", days=-1, **changes):
    fields = {
        "content_en": "Sample",
        "content_ko": "예시",
        "content_zh": "示例",
        "change_type": "material",
        "effective_at": timezone.now() + timedelta(days=days),
        **changes,
    }
    return ConsentVersion.objects.create(kind=kind, version=version, **fields)


def add_member(username="UP-TEST-001"):
    return User.objects.create_user(username, member_type="student")


class ConsentTests(TestCase):
    """동의 저장, 철회, 문구 버전 검사"""

    def setUp(self):
        self.user = add_member()
        self.terms = add_version("terms")
        add_version("privacy")
        add_version("recording_ai")

    def assertRejected(self, constraint, save):
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            save()
        self.assertIn(constraint, str(caught.exception))

    def assertInvalid(self, details, language, agreed_versions):
        with self.assertRaises(ApiError) as caught:
            consents.save_consents(self.user, language, agreed_versions)
        self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual(caught.exception.code, "VALIDATION_ERROR")
        self.assertEqual(caught.exception.details, details)
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def assertVersionChanged(self, agreed_versions):
        with self.assertRaises(ApiError) as caught:
            consents.save_consents(self.user, "en", agreed_versions)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.code, "CONSENT_VERSION_CHANGED")

    # ----- 저장하는 순간에 새 버전이 적용되는 경우 -----

    def test_new_version_starts_while_saving(self):
        """저장을 시작한 시각 하나로 판단한다. 도중에 v2가 적용돼도 섞이지 않는다."""
        start = timezone.now()
        add_version("terms", "v2", effective_at=start + timedelta(seconds=1))
        later = start + timedelta(seconds=2)
        for _ in range(2):  # 두 번째는 이미 동의한 상태
            with patch("django.utils.timezone.now", side_effect=chain([start], repeat(later))):
                consents.save_consents(self.user, "en", {"terms": "v1"})
        record = ConsentRecord.objects.get()
        self.assertEqual((record.consent_version, record.agreed_at), (self.terms, start))

    def test_new_version_starts_exactly_now(self):
        start = timezone.now()
        add_version("terms", "v2", effective_at=start)
        with patch("django.utils.timezone.now", return_value=start):
            self.assertVersionChanged({"terms": "v1"})
            consents.save_consents(self.user, "en", {"terms": "v2"})
        self.assertEqual(ConsentRecord.objects.get().consent_version.version, "v2")

    # ----- 저장 -----

    def test_save_required_consents(self):
        self.assertEqual(consents.get_missing_kinds(self.user), ["terms", "privacy"])
        consents.save_consents(self.user, "ko", {"terms": "v1", "privacy": "v1"})
        self.assertEqual(consents.get_missing_kinds(self.user), [])
        record = ConsentRecord.objects.get(consent_version=self.terms)
        self.assertEqual((record.user, record.language), (self.user, "ko"))
        self.assertIsNotNone(record.agreed_at)

    def test_consent_belongs_to_one_member(self):
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        other = add_member("UP-TEST-002")
        self.assertEqual(consents.get_missing_kinds(other), ["terms", "privacy"])

    def test_saving_twice_keeps_one_record(self):
        consents.save_consents(self.user, "en", {"terms": "v1"})
        consents.save_consents(self.user, "en", {"terms": "v1"})
        self.assertEqual(ConsentRecord.objects.count(), 1)

    def test_one_wrong_version_saves_nothing(self):
        for wrong in ["v0", "", "V1", " v1", None]:
            with self.subTest(wrong):
                self.assertVersionChanged({"terms": "v1", "privacy": wrong})
                self.assertEqual(ConsentRecord.objects.count(), 0)

    def test_wrong_language_is_rejected(self):
        for wrong in ["ja", "EN", "", None]:
            with self.subTest(wrong):
                details = {"language": "invalid_choice"}
                self.assertInvalid(details, wrong, {"terms": "v1"})

    def test_empty_or_unknown_consent_is_rejected(self):
        self.assertInvalid({"consents": "required"}, "en", {})
        details = {"consents": "invalid_choice"}
        self.assertInvalid(details, "en", {"terms": "v1", "ads": "v1"})

    # ----- 문구 버전 -----

    def test_new_version_requires_consent_again(self):
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        add_version("terms", "v2", days=0, change_type="wording")
        self.assertEqual(consents.get_missing_kinds(self.user), ["terms"])
        self.assertVersionChanged({"terms": "v1"})  # 예전 버전
        consents.save_consents(self.user, "en", {"terms": "v2"})
        self.assertEqual(consents.get_missing_kinds(self.user), [])
        self.assertEqual(ConsentRecord.objects.count(), 3)

    def test_future_version_is_not_used_yet(self):
        add_version("terms", "v2", days=1)
        self.assertEqual(consents.get_current_versions()["terms"], self.terms)
        self.assertVersionChanged({"terms": "v2"})

    def test_missing_text_does_not_skip_consent(self):
        ConsentVersion.objects.all().delete()
        self.assertEqual(consents.get_missing_kinds(self.user), ["terms", "privacy"])

    def test_checking_consent_does_not_read_the_text(self):
        """회원 요청마다 하는 확인이다. 약관 전문까지 읽으면 요청이 모두 느려진다."""
        with CaptureQueriesContext(connection) as queries:
            consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
            self.assertEqual(consents.get_missing_kinds(self.user), [])
            self.assertEqual(consents.get_consent_status(self.user)[0]["agreedVersion"], "v1")
        for query in queries:
            self.assertNotIn("content_", query["sql"])
        with self.assertNumQueries(1):  # 문구를 보여 줄 때는 한 번에 읽는다.
            self.assertEqual(consents.get_current_versions(with_text=True)["terms"].content_ko, "예시")

    def test_text_cannot_be_changed(self):
        """save()뿐 아니라 우회하는 방법도 모두 막는다. 아직 동의한 회원이 없어도 같다."""
        self.terms.content_en = "Changed"
        with self.assertRaises(ValueError):
            self.terms.save()

        def run_sql():
            with connection.cursor() as cursor:
                cursor.execute("UPDATE accounts_consentversion SET content_en = 'x'")

        texts = ConsentVersion.objects.all()
        copy = ConsentVersion(
            kind="terms",
            version="v1",
            content_en="Changed",
            content_ko="변경",
            content_zh="更改",
            change_type="material",
            effective_at=timezone.now(),
        )
        for name, change in {
            "update": lambda: texts.update(content_en="Changed"),
            "bulk_update": lambda: texts.bulk_update([self.terms], ["content_en"]),
            "bulk_create": lambda: texts.bulk_create(
                [copy],
                update_conflicts=True,
                unique_fields=["kind", "version"],
                update_fields=["content_en"],
            ),
            "sql": run_sql,
        }.items():
            with self.subTest(name):
                self.assertRejected("consent_version_immutable", change)
        self.assertEqual(texts.get(kind="terms").content_en, "Sample")

    def test_agreed_text_and_member_cannot_be_deleted(self):
        consents.save_consents(self.user, "en", {"terms": "v1"})
        with self.assertRaises(ProtectedError):
            self.terms.delete()
        with self.assertRaises(ProtectedError):
            self.user.delete()

    # ----- 철회 -----

    def test_withdraw_and_agree_again(self):
        consents.save_consents(self.user, "en", {"terms": "v1", "recording_ai": "v1"})
        consents.withdraw_recording_consent(self.user)
        self.assertEqual(consents.get_valid_kinds(self.user), {"terms"})

        withdrawn = ConsentRecord.objects.get(withdrawn_at__isnull=False)
        consents.withdraw_recording_consent(self.user)
        consents.save_consents(self.user, "en", {"recording_ai": "v1"})
        self.assertIn("recording_ai", consents.get_valid_kinds(self.user))
        # 철회한 기록은 그대로 남는다.
        again = ConsentRecord.objects.get(pk=withdrawn.pk)
        self.assertEqual(again.withdrawn_at, withdrawn.withdrawn_at)
        self.assertEqual(ConsentRecord.objects.count(), 3)

    # ----- DB 제약 -----

    def test_database_rejects_wrong_values(self):
        def record(**changes):
            fields = {"consent_version": self.terms, "language": "en", **changes}
            return lambda: ConsentRecord.objects.create(user=self.user, **fields)

        record()()
        self.assertRejected("consent_record_active_unique", record())
        self.assertRejected(
            "consent_record_language_valid",
            record(language="ja", withdrawn_at=timezone.now()),
        )
        self.assertRejected("consent_version_unique", lambda: add_version("terms"))
        self.assertRejected("consent_version_kind_valid", lambda: add_version("ads"))
        self.assertRejected(
            "consent_version_change_type_valid",
            lambda: add_version("terms", "v2", change_type="other"),
        )

    def test_database_rejects_blank_text_and_version(self):
        for field in ["content_en", "content_ko", "content_zh"]:
            for blank in ["", " \n\t"]:
                with self.subTest(field=field, blank=blank):
                    self.assertRejected(
                        "consent_version_content_not_blank",
                        lambda: add_version("terms", "v2", **{field: blank}),
                    )
        for version in ["", " ", "v 2", " v2"]:
            with self.subTest(version=version):
                self.assertRejected(
                    "consent_version_name_valid",
                    lambda: add_version("terms", version),
                )


class ConsentAtTheSameTimeTests(TransactionTestCase):
    """첫 번째 요청이 끝나기 전에 두 번째 요청이 오는 경우

    첫 번째 요청을 저장하지 않은 채로 두고 두 번째를 시작한다.
    두 번째가 DB에서 기다리기 시작한 것을 확인한 뒤 첫 번째를 저장한다.
    """

    def setUp(self):
        self.user = add_member()
        self.terms = add_version("terms")
        add_version("recording_ai")

    def agree(self, kind="terms"):
        consents.save_consents(self.user, "en", {kind: "v1"})

    def withdraw(self):
        consents.withdraw_recording_consent(self.user)

    def is_waiting(self):
        """내 트랜잭션이 끝나기를 기다리는 다른 연결이 있는지"""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_locks WHERE NOT granted"
                " AND pg_backend_pid() = ANY(pg_blocking_pids(pid))"
            )
            return cursor.fetchone()[0] > 0

    def run_together(self, first, second, wait_until=None):
        """두 번째 요청에서 난 오류를 돌려준다. 없으면 None

        wait_until: 이 시각이 지난 뒤에 첫 번째를 저장한다.
        """
        errors = []

        def run_second():
            try:
                second()
            except Exception as error:
                errors.append(error)
            finally:
                connection.close()

        thread = Thread(target=run_second)
        with transaction.atomic():
            first()
            thread.start()
            deadline = time.monotonic() + 10
            while not self.is_waiting():
                self.assertLess(time.monotonic(), deadline, "기다리지 않고 끝났다.")
                time.sleep(0.01)
            while wait_until and timezone.now() <= wait_until:
                time.sleep(0.01)
        thread.join()
        return errors[0] if errors else None

    def test_agree_twice(self):
        self.assertIsNone(self.run_together(self.agree, self.agree))
        self.assertEqual(ConsentRecord.objects.count(), 1)

    def test_withdraw_while_agreeing(self):
        agree = lambda: self.agree("recording_ai")
        self.assertIsNone(self.run_together(agree, self.withdraw))
        self.assertEqual(consents.get_valid_kinds(self.user), set())

    def test_agree_while_withdrawing(self):
        self.agree("recording_ai")
        agree = lambda: self.agree("recording_ai")
        self.assertIsNone(self.run_together(self.withdraw, agree))
        self.assertEqual(consents.get_valid_kinds(self.user), {"recording_ai"})
        self.assertEqual(ConsentRecord.objects.count(), 2)

    # ----- 동의 저장과 문구 등록·수정·삭제가 겹치는 경우 -----

    def assertVersionChanged(self, error):
        self.assertIsInstance(error, ApiError)
        self.assertEqual(error.code, "CONSENT_VERSION_CHANGED")
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def add_new_terms(self):
        add_version("terms", "v2", days=0)

    def test_agree_while_new_version_is_being_added(self):
        """새 버전 등록이 끝나기를 기다린 뒤, 예전 버전 동의를 거절한다."""
        self.assertVersionChanged(self.run_together(self.add_new_terms, self.agree))

    def test_add_new_version_while_agreeing(self):
        """동의가 먼저면 새 버전은 그 뒤에 등록된다. 회원은 새 버전에 다시 동의한다."""
        self.assertIsNone(self.run_together(self.agree, self.add_new_terms))
        self.assertEqual(ConsentRecord.objects.get().consent_version, self.terms)
        self.assertIn("terms", consents.get_missing_kinds(self.user))
        consents.save_consents(self.user, "en", {"terms": "v2"})
        self.assertNotIn("terms", consents.get_missing_kinds(self.user))

    def test_new_version_starts_while_waiting(self):
        """앞 요청을 기다리는 동안 새 버전이 적용되면 예전 버전 동의를 거절한다."""
        start = timezone.now() + timedelta(seconds=1)
        add_version("terms", "v2", effective_at=start)
        lock = lambda: deletion.lock_user(self.user)
        self.assertVersionChanged(self.run_together(lock, self.agree, start))

    def test_change_text_while_agreeing(self):
        """동의는 저장되고 문구 수정은 거절된다."""
        change = lambda: ConsentVersion.objects.update(content_en="Changed")
        error = self.run_together(self.agree, change)
        self.assertIn("consent_version_immutable", str(error))
        self.assertEqual(ConsentRecord.objects.count(), 1)

    def test_delete_text_while_agreeing(self):
        """동의는 저장되고 문구 삭제는 거절된다."""
        error = self.run_together(self.agree, self.terms.delete)
        self.assertIsInstance(error, IntegrityError)
        self.assertEqual(ConsentRecord.objects.get().consent_version, self.terms)

    def test_other_members_do_not_wait(self):
        """다른 회원의 동의는 기다리지 않고 저장된다."""
        other = add_member("UP-TEST-002")

        def agree_other():
            consents.save_consents(other, "en", {"terms": "v1"})
            connection.close()

        thread = Thread(target=agree_other)
        with transaction.atomic():
            self.agree()
            thread.start()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(ConsentRecord.objects.count(), 2)


@override_settings(DEBUG=True)
class CreateTestDataTests(TestCase):
    def run_command(self, allowed_db=None):
        output = StringIO()
        if allowed_db is None:
            allowed_db = connection.settings_dict["NAME"]
        with override_settings(TEST_DATA_DB=allowed_db):
            call_command("create_test_data", stdout=output)
        return output.getvalue()

    def test_creates_members_and_texts(self):
        output = self.run_command()
        self.assertEqual(ConsentVersion.objects.count(), 3)
        password = output.split("비밀번호: ")[1].strip()
        for username in ["UP-TEST-001", "UP-TEST-002"]:
            user = User.objects.get(username=username)
            self.assertTrue(user.check_password(password))
            self.assertEqual(consents.get_missing_kinds(user), ["terms", "privacy"])

    def test_running_again_changes_nothing(self):
        self.run_command()
        before = list(User.objects.order_by("pk").values())
        texts = list(ConsentVersion.objects.order_by("pk").values())
        output = self.run_command()
        self.assertNotIn("새로 만든 회원의 비밀번호", output)
        self.assertEqual(list(User.objects.order_by("pk").values()), before)
        self.assertEqual(list(ConsentVersion.objects.order_by("pk").values()), texts)

    def test_existing_member_with_the_same_id_is_untouched(self):
        real = User.objects.create_user(
            "UP-TEST-001", password="real-pass-1", member_type="student", language="ko"
        )
        before = User.objects.filter(pk=real.pk).values().get()
        output = self.run_command()
        self.assertIn("비밀번호를 바꾸지 마세요", output)
        self.assertEqual(User.objects.filter(pk=real.pk).values().get(), before)
        self.assertTrue(User.objects.filter(username="UP-TEST-002").exists())

    def test_approved_text_stays_in_use(self):
        now_used = add_version("terms", "2027-01")
        scheduled = add_version("privacy", "2027-02", days=30)
        self.run_command()
        self.assertEqual(consents.get_current_versions()["terms"], now_used)
        for text in [now_used, scheduled]:
            self.assertEqual(ConsentVersion.objects.get(kind=text.kind), text)

    def test_refuses_to_run_on_a_database_not_named(self):
        for name in ["", "pilates_dev"]:
            with self.subTest(name), self.assertRaisesMessage(CommandError, "TEST_DATA_DB"):
                self.run_command(allowed_db=name)
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(ConsentVersion.objects.count(), 0)

    def test_refuses_to_run_in_production(self):
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            self.run_command()
        self.assertEqual(User.objects.count(), 0)

    def test_refuses_to_run_on_a_remote_database(self):
        remote = {**connection.settings_dict, "HOST": "db.example.com"}
        with (
            patch.object(connection, "settings_dict", remote),
            self.assertRaises(CommandError),
        ):
            self.run_command()
        self.assertEqual(User.objects.count(), 0)


class SharedDevDbTests(TestCase):
    """공용 개발 서버(DJANGO_DEBUG=False)에서는 주소, 이름, DB 권한이 모두 맞아야 테스트 데이터를 만든다."""

    def run_command(self, host="db.dev.example.com", name=None, role=None):
        database = {**connection.settings_dict, "HOST": "db.dev.example.com"}
        with (
            patch.object(connection, "settings_dict", database),
            patch("accounts.local_only.TEST_DATA_ROLE", role or connection.settings_dict["USER"]),
            override_settings(
                DEBUG=False,
                TEST_DATA_HOST=host,
                TEST_DATA_DB=connection.settings_dict["NAME"] if name is None else name,
            ),
        ):
            call_command("create_test_data", stdout=StringIO())

    def test_creates_test_data_on_the_shared_dev_database(self):
        self.run_command()  # 권한 이름 자리에 지금 계정을 넣어, 권한이 있는 경우를 만든다.
        self.assertEqual(User.objects.count(), 2)

    def test_refuses_when_any_condition_is_missing(self):
        for label, change, message in [
            ("주소 없음(운영)", {"host": ""}, "TEST_DATA_HOST"),
            ("이름 없음(운영)", {"name": ""}, "TEST_DATA_DB"),
            ("다른 주소", {"host": "db.prod.example.com"}, "TEST_DATA_HOST"),
            ("다른 DB", {"name": "pilates_prod"}, "TEST_DATA_DB"),
            ("DB에 권한이 없음", {"role": "no_such_role"}, "no_such_role"),
        ]:
            with self.subTest(label), self.assertRaisesMessage(CommandError, message):
                self.run_command(**change)
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(ConsentVersion.objects.count(), 0)

    def test_deploy_check_warns_when_test_data_is_allowed(self):
        for values, expected in [
            ({"TEST_DATA_HOST": "", "TEST_DATA_DB": ""}, []),
            ({"TEST_DATA_HOST": "db.dev.example.com", "TEST_DATA_DB": ""}, ["accounts.W005"]),
            ({"TEST_DATA_HOST": "", "TEST_DATA_DB": "pilates_dev"}, ["accounts.W005"]),
        ]:
            with self.subTest(values), override_settings(**values):
                self.assertEqual([item.id for item in check_test_data(None)], expected)
