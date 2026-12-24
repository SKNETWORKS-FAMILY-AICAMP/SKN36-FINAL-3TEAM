from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts import consents, deletion
from accounts.local_only import TEST_MEMBERS, get_test_member, is_test_text, require_test_db
from accounts.models import ConsentRecord
from practice import rubric
from practice.models import Attempt, EvaluationResult
from practice.records import SYDNEY

USERNAME = "UP-TEST-001"
EMPTY_USERNAME = "UP-TEST-002"  # 기록이 없는 화면을 확인할 때 쓴다.

# 아래 값은 모두 지어낸 것이다. 확정된 동작 ID나 실제 평가 결과가 아니다.
MOTION_ID = "reformer-001"  # Footwork (Parallel Heels)
RUBRIC_VERSION = rubric.CURRENT

# 최신순. (며칠 전, 상태, 점수, 다시 분석한 횟수)
ATTEMPTS = [
    (0, "completed", 87, 0),
    (0, "deferred", None, 0),
    (1, "failed", None, 2),
    (1, "completed", 80, 1),
    (2, "completed", 90, 0),
    (4, "completed", 71, 0),
    (10, "completed", 64, 0),
    (20, "completed", 95, 0),
    (120, "completed", 60, 0),
]


# TODO(TEMP): views.py의 테스트용 API와 run_test_evaluation이 함께 쓴다. 둘 다 지우면 삭제
def require_test_practice(user, consent):
    """로컬 테스트 DB, 로컬 저장소, 테스트 회원, 테스트용 녹음 동의가 모두 맞지 않으면 멈춘다.

    요청을 받은 뒤에 바뀔 수 있으므로, 회원을 잠근 채로 저장하기 직전에도 부른다.
    """
    require_test_db()
    if settings.RECORDING_STORAGE != "local":
        raise CommandError("backend/.env의 RECORDING_STORAGE가 local일 때만 실행할 수 있습니다.")
    if user.username not in TEST_MEMBERS:
        raise CommandError("테스트 회원이 아닙니다.")
    get_test_member(user.username)
    if consent.user_id != user.pk or not is_test_text(consent.consent_version):
        raise CommandError("테스트용 동의 문구가 아닙니다. 테스트 전용 DB인지 확인하세요.")


class Command(BaseCommand):
    help = f"{USERNAME}에 가짜 연습 기록을 만듭니다. 이미 있는 기록은 바꾸거나 지우지 않습니다."

    @transaction.atomic
    def handle(self, *args, **options):
        require_test_db()
        user = get_test_member(USERNAME)
        deletion.lock_user(user)  # 동시에 두 번 실행해도 한 번만 만든다.
        self.check_empty_member()

        # 만든 기록은 request_key로 알아본다. 하나라도 있으면 아무것도 하지 않는다.
        if Attempt.objects.filter(user=user, request_key__startswith="test-practice-").exists():
            self.stdout.write("연습 기록: 이미 있어서 그대로 둠")
            return
        consent = self.get_consent(user)
        now = timezone.now()
        for number, values in enumerate(ATTEMPTS, start=1):
            self.create_attempt(user, consent, now, number, *values)
        self.stdout.write(f"연습 기록: {USERNAME}에 {len(ATTEMPTS)}개를 만듦")

    def check_empty_member(self):
        """기록이 없는 화면을 확인할 회원에게 기록이 있으면 알리기만 한다."""
        count = Attempt.objects.filter(user__username=EMPTY_USERNAME).count()
        if count:
            self.stdout.write(
                f"{EMPTY_USERNAME}: 연습 기록이 {count}개 있어 빈 화면을 확인할 수 없음. "
                "지우지 않고 그대로 둠"
            )

    def get_consent(self, user):
        """회원이 화면에서 직접 한 동의를 찾는다. 여기서 대신 동의하지 않는다."""
        valid = consents.get_valid_kinds(user)
        missing = [kind.value for kind in consents.Kind if kind not in valid]
        if missing:
            raise CommandError(
                f"{USERNAME}의 유효한 동의가 없습니다: {', '.join(missing)}. "
                "화면에서 이 회원으로 로그인해 약관과 녹음에 동의한 뒤 다시 실행하세요. "
                "(backend/README.md 6번)"
            )
        version = consents.get_current_versions()[consents.Kind.RECORDING_AI]
        if not is_test_text(version):
            raise CommandError("테스트용 동의 문구가 아닙니다. 테스트 전용 DB인지 확인하세요.")
        return ConsentRecord.objects.get(
            user=user, consent_version=version, withdrawn_at__isnull=True
        )

    def get_time(self, now, number, days_ago):
        """시드니 날짜로 며칠 전. number가 클수록 조금씩 이르게 해서 순서를 정한다."""
        today = now.astimezone(SYDNEY).date()
        gap = timedelta(microseconds=number)
        if days_ago:
            # 낮 12시로 두면 서머타임이 바뀌어도 날짜가 밀리지 않는다.
            return datetime.combine(today - timedelta(days=days_ago), time(12), SYDNEY) - gap
        # 자정 직후에 실행해도 어제로 넘어가지 않게 한다.
        midnight = datetime.combine(today, time(0), SYDNEY)
        return max(now, midnight + timedelta(microseconds=len(ATTEMPTS))) - gap

    def create_attempt(self, user, consent, now, number, days_ago, status, score, retries):
        attempt = Attempt.objects.create(
            user=user,
            consent_record=consent,
            processing_consent_record=consent,
            motion_id=MOTION_ID,
            level=Attempt.Level.BEGINNER,
            save_original=False,  # 실제 녹음 파일이 없으므로 재생할 수 없는 기록으로 만든다.
            request_key=f"test-practice-{number}",
            status=status,
            retry_count=retries,
            run_no=retries + 1,
            rubric_version=RUBRIC_VERSION,
            failure_reason="ai_error" if status == "failed" else "",
            created_at=self.get_time(now, number, days_ago),
        )
        if score is not None:
            EvaluationResult.objects.create(
                attempt=attempt,
                run_no=attempt.run_no,
                overall_score=score,
                # 모든 항목이 같은 점수면 가중합도 그 점수다.
                criteria=[
                    {"key": key, "score": score, "reason": "[TEST ONLY] Sample reason."}
                    for key in rubric.WEIGHTS[RUBRIC_VERSION]
                ],
                correction="[TEST ONLY] Not a real evaluation.",
                rubric_version=RUBRIC_VERSION,
                evaluation_model="test-only",
                prompt_version="test-only",
            )
