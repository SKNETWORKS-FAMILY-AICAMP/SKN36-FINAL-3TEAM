import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.local_only import TEST_MEMBERS, require_test_db
from practice import attempts, rubric
from practice.management.commands.create_test_practice import require_test_practice
from practice.models import Attempt

# TODO(TEMP): 가짜 평가. 실제 STT와 AI 평가를 연결하면 이 명령을 삭제
# 점수와 문장은 모두 지어낸 값이다. 녹음은 열지 않고 외부로 보내지 않는다. 종합 점수는 저장 함수가 계산한다.
SCORES = {"completeness": 80, "accuracy": 100, "structure": 85, "teaching": 70, "naturalness": 100}
RESULT = {
    "criteria": [
        {"key": key, "score": score, "reason": f"[TEST ONLY] Sample reason for {key}."}
        for key, score in SCORES.items()
    ],
    "correction": "[TEST ONLY] Not a real evaluation.",
    "rubric_version": rubric.CURRENT,
    "evaluation_model": "test-only",
    "prompt_version": "test-only",
}


class Command(BaseCommand):
    help = "테스트 회원의 연습 하나를 가짜 결과로 끝냅니다. 로컬 테스트 DB에서만 실행됩니다."

    def add_arguments(self, parser):
        parser.add_argument("attempt_id", type=uuid.UUID, help="제출할 때 받은 연습 번호 하나")
        parser.add_argument(
            "--run-no", type=int, required=True, help="평가할 실행 번호. 다시 분석하면 1씩 커진다."
        )
        parser.add_argument(
            "--result", choices=["completed", "deferred", "failed"], default="completed"
        )

    def handle(self, *args, attempt_id, run_no, result, **options):
        require_test_db()
        # 다른 회원의 연습은 잠그지도 않고 없는 것과 똑같이 답한다.
        found = Attempt.objects.filter(
            pk=attempt_id, user__username__in=TEST_MEMBERS, rubric_version=rubric.CURRENT
        )
        if not found.exists():
            raise CommandError("테스트 회원이 제출한 연습 중에 이 번호가 없습니다.")

        with transaction.atomic():
            attempt = self.lock(attempt_id)
            if attempt.run_no != run_no:
                raise CommandError(
                    f"실행 번호가 달라서 평가하지 않았습니다. 지금 번호: {attempt.run_no}"
                )
            started = attempts.start(attempt_id, run_no)
        # 동의를 철회했으면 start()가 분석을 끝내므로, 그 내용이 저장된 뒤에 알린다.
        if started is None:
            attempt.refresh_from_db()
            raise CommandError(
                f"기다리는 연습이 아니라서 평가하지 않았습니다. 지금 상태: {attempt.status}"
                + (f" ({attempt.failure_reason})" if attempt.failure_reason else "")
            )
        with transaction.atomic():
            self.lock(attempt_id)
            saved = attempts.save_result(
                attempt_id, run_no, result, RESULT if result == "completed" else None
            )
        if saved != attempts.SAVED:
            raise CommandError("그사이 분석이 끝났거나 다시 시작돼서 결과를 저장하지 않았습니다.")
        self.stdout.write(f"가짜 평가: {result}, {saved}")

    def lock(self, attempt_id):
        """회원과 연습을 잠그고 테스트 조건을 다시 확인한다. 맞지 않으면 아무것도 바꾸지 않는다."""
        user, attempt = attempts.lock_attempt(attempt_id)
        require_test_practice(user, attempt.processing_consent_record)
        return attempt
