"""마이페이지와 연습 기록 API (docs/policies/api.md 4장, 5장)

권한을 적지 않았으므로 로그인하고 약관에 동의한 회원만 쓸 수 있다.
5장(제출, 결과, 다시 분석)은 형식이 확정되기 전이라 로컬 테스트 DB의 테스트 회원만 쓸 수 있다.
"""

from django.core.management import CommandError
from django.http import FileResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import auth, consents
from accounts.local_only import TEST_MEMBERS, get_test_member, require_test_db
from config.api import ApiError, PageSerializer

from . import attempts, audio, recordings, records, rubric, storage
from .management.commands.create_test_practice import MOTION_ID, require_test_practice
from .models import Attempt


class DashboardView(APIView):
    """GET /me/dashboard: 점수, 잔디, 이어서 하기"""

    def get(self, request):
        return Response(records.get_dashboard(request.user))


# TODO(PENDING): api.md 5장이 확정되면 TestMember, TestOnlyMixin과 test_only를 지우고 모든 회원에게 연다.
class TestMember(auth.Member):
    """create_test_data가 만든 테스트 회원만. 저장하기 직전(auth.lock_request)에도 다시 확인한다."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.user.username not in TEST_MEMBERS:
            raise ApiError(404, "NOT_FOUND")
        try:
            get_test_member(request.user.username)
        except CommandError:
            raise ApiError(404, "NOT_FOUND") from None
        return True


class TestOnlyMixin:
    """개발 모드이고 .env에 적은 로컬 테스트 DB가 아니면 로그인도 확인하지 않고 404"""

    test_only = None  # 막을 요청. None이면 전부

    def is_test_only(self, request):
        return self.test_only is None or request.method in self.test_only

    def initial(self, request, *args, **kwargs):
        if self.is_test_only(request):
            try:
                require_test_db()
            except CommandError:
                raise ApiError(404, "NOT_FOUND") from None
        super().initial(request, *args, **kwargs)

    def get_permissions(self):
        return [TestMember()] if self.is_test_only(self.request) else super().get_permissions()


def check_test_only(user, consent):
    """저장소가 없으면 503, 테스트 회원이나 테스트용 동의가 아니면 404. 저장하기 직전에 부른다."""
    storage.get()
    try:
        require_test_practice(user, consent)
    except CommandError:
        raise ApiError(404, "NOT_FOUND") from None


class SubmitSerializer(serializers.Serializer):
    audio = serializers.FileField(allow_empty_file=True)  # 빈 파일은 audio.py가 422로 거절한다.
    # TODO(PENDING): 평가할 수 있는 동작을 콘텐츠에서 확인. 지금은 테스트 동작 하나만 받음
    motionId = serializers.ChoiceField([MOTION_ID])
    level = serializers.ChoiceField(Attempt.Level.choices)
    # BooleanField는 빠뜨린 값을 거짓으로 보므로 쓰지 않는다.
    saveOriginal = serializers.ChoiceField(["true", "false"])
    requestKey = serializers.CharField(max_length=64)


class AttemptsView(TestOnlyMixin, APIView):
    """GET /practice/attempts: 내 연습 기록. POST: 녹음 제출"""

    parser_classes = [MultiPartParser]
    test_only = ["POST"]

    def get(self, request):
        query = PageSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page, page_size = query.validated_data["page"], query.validated_data["pageSize"]
        return Response(records.get_attempt_list(request.user, page, page_size))

    def post(self, request):
        form = SubmitSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        values = {
            "motion_id": data["motionId"],
            "level": data["level"],
            "save_original": data["saveOriginal"] == "true",
        }
        key = data["requestKey"]
        attempt = Attempt.objects.filter(user=request.user, request_key=key).first()
        if attempt is None:
            # 동의하지 않았거나 테스트 조건이 아닌 녹음은 임시로도 저장하지 않는다.
            check_test_only(request.user, attempts.get_recording_consent(request.user))
            with recordings.hold(data["audio"]) as upload, auth.lock_request(self):
                attempt = attempts.submit(
                    request.user, upload, request_key=key, rubric_version=rubric.CURRENT, **values
                )
                # 맞지 않으면 방금 저장한 것도 모두 취소된다.
                check_test_only(request.user, attempt.processing_consent_record)
            if attempt.recording.s3_key == upload.key:
                return accepted(attempt)
        # 같은 번호로 먼저 온 제출이 있다. 동시에 온 것도 여기서 확인한다.
        return self.answer_again(attempt, data["audio"], values)

    def answer_again(self, attempt, file, values):
        """처음과 같은 제출이면 처음 연습을 돌려준다. 새로 저장하는 것은 없지만 확인은 첫 제출과 같다."""
        check_test_only(self.request.user, attempt.processing_consent_record)
        result = attempts.compare_audio(attempt, file)
        # 비교하는 동안 로그아웃했거나 조건이 달라졌을 수 있다. 같은지 다른지도 그다음에 알려 준다.
        with auth.lock_request(self):
            attempt.refresh_from_db()
            check_test_only(self.request.user, attempt.processing_consent_record)
            attempts.check_same(attempt, result, **values)
        return accepted(attempt)


def accepted(attempt):
    return Response({"attemptId": str(attempt.pk), "status": attempt.status}, status=202)


class AttemptView(TestOnlyMixin, APIView):
    """GET /practice/attempts/{attemptId}: 내 연습의 상태와 결과"""

    def get(self, request, attempt_id):
        attempt = records.get_attempt(request.user, attempt_id)
        if attempt is None:
            raise ApiError(404, "NOT_FOUND")
        now = timezone.now()
        return Response(records.describe(attempt, now, self.why_blocked(attempt, now)))

    def why_blocked(self, attempt, now):
        """다시 분석할 수 없는 까닭. 순서는 api.md의 retryBlockedReason과 같다."""
        if attempt.status in (Attempt.Status.COMPLETED, Attempt.Status.DEFERRED):
            return None
        agreed = consents.Kind.RECORDING_AI in consents.get_valid_kinds(attempt.user)
        failed = attempt.status == Attempt.Status.FAILED
        if failed and not agreed and attempt.processing_consent_record.withdrawn_at:
            return "consent_withdrawn"
        reason = attempts.why_not_retry(attempt, now, rubric.MAX_RETRIES)
        return reason or (None if agreed else "consent_outdated")


class RetryView(TestOnlyMixin, APIView):
    """POST /practice/attempts/{attemptId}/retry: 실패한 연습을 다시 분석"""

    def post(self, request, attempt_id):
        run_no = request.data.get("runNo") if isinstance(request.data, dict) else None
        with auth.lock_request(self):
            attempt = attempts.retry(
                request.user,
                attempt_id,
                run_no,
                rubric_version=rubric.CURRENT,
                max_retries=rubric.MAX_RETRIES,
            )
            check_test_only(request.user, attempt.processing_consent_record)
        return accepted(attempt)


@method_decorator(never_cache, name="dispatch")
class RecordingUrlView(APIView):
    """GET /practice/attempts/{attemptId}/recording-url: 보관한 내 녹음을 들을 임시 주소"""

    def get(self, request, attempt_id):
        return Response(recordings.get_play_url(request.user, attempt_id))


@method_decorator(never_cache, name="dispatch")
class LocalRecordingView(APIView):
    """GET /dev/recordings: 위에서 준 개발용 주소. 운영과 S3에서는 항상 404"""

    permission_classes = [AllowAny]

    def get(self, request):
        name = storage.read_token(request.query_params.get("token", ""))
        if name is None or not storage.is_ready():
            raise ApiError(404, "NOT_FOUND")
        try:
            file = storage.get().open(name)
        except FileNotFoundError:
            raise ApiError(404, "NOT_FOUND") from None
        return FileResponse(file, content_type=audio.CONTENT_TYPES[name.rpartition(".")[2]])
