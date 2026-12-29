"""녹음 파일의 저장, 보관, 삭제 (docs/policies/database.md 5장)

파일 작업은 느리고 되돌릴 수 없으므로 DB를 잠근 채로 하지 않는다.
어디서 멈춰도 settle()을 다시 부르면 이어서 끝난다.
"""

import hashlib
import logging
import secrets
from contextlib import contextmanager
from datetime import timedelta
from typing import NamedTuple
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts import deletion
from accounts.consents import is_recording_withdrawn
from config.api import ApiError

from . import audio, bucket_owner, storage
from .models import Attempt, Recording
from .records import can_play

logger = logging.getLogger(__name__)

TEMP, SAVING, ORIGINAL = "temp", "saving", "original"  # 폴더 이름. 뜻은 storage.py에 있다.
KEEP_FAILED = timedelta(hours=24)
ORPHAN_AGE = timedelta(hours=24)
URL_SECONDS = 5 * 60
PLAY_SALT = "practice.recording"

Status = Attempt.Status


def get_files():
    """녹음 저장소. S3 버킷이 다른 DB의 것이면 저장, 재생, 이동, 삭제를 모두 503으로 막는다."""
    files = storage.get()
    if settings.RECORDING_STORAGE == "s3":
        bucket_owner.require(files, lambda: find_orphans(timezone.now()))
    return files


# ----- 저장 -----


class Upload(NamedTuple):
    key: str
    duration_ms: int


def save_temp(file, *, save_original):
    """확인을 통과한 녹음을 저장한다. 제출할 때는 hold()를 쓴다.

    save_original은 회원의 선택이다. Save면 S3가 저절로 지우지 않는 폴더에 처음부터 넣는다.
    """
    files = get_files()
    extension, milliseconds = audio.check(file)
    # 회원 번호나 이름을 넣지 않는다.
    key = f"{SAVING if save_original else TEMP}/{secrets.token_hex(16)}.{extension}"
    try:
        files.save(key, file)
    except FileExistsError:  # 다른 녹음의 파일이다. 지우지 않는다.
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE") from None
    except Exception:
        discard(key)  # 일부만 저장됐을 수 있다.
        raise
    return Upload(key, milliseconds)


@contextmanager
def hold(file, *, save_original):
    """녹음을 저장하고, 끝났을 때 DB에 연결되지 않았으면 지운다.

    저장에 실패한 제출, 같은 요청이 두 번 온 제출의 파일이 남지 않는다.
    DB 트랜잭션보다 바깥에 둔다. 예는 attempts.submit()에 있다.
    """
    upload = save_temp(file, save_original=save_original)
    try:
        yield upload
    finally:
        if not Recording.objects.filter(s3_key=upload.key).exists():
            discard(upload.key)


def discard(key):
    """DB에 연결하지 못한 파일을 지운다. 지우지 못해도 원래 오류를 가리지 않는다."""
    try:
        storage.get().delete(key)
    except Exception as error:
        logger.error("Unused recording was not deleted: %s", type(error))


def keep_for_retry(attempt, now):
    """실패·보류한 녹음을 24시간 둔다. 이미 정했으면 늘리지 않는다."""
    Recording.objects.filter(
        attempt=attempt, kind=Recording.Kind.TEMP, deleted_at=None, expires_at=None
    ).update(expires_at=now + KEEP_FAILED)


# ----- 분석이 끝난 뒤 정리 -----


def next_step(recording, now):
    """이 녹음에 할 일: "move", "delete", 없으면 None. 바꾸면 find_unsettled()도 함께 바꾼다."""
    attempt = recording.attempt
    if recording.deleted_at or attempt.status in (Status.QUEUED, Status.PROCESSING):
        return None
    if attempt.status == Status.COMPLETED:
        if not attempt.save_original:
            return "delete"
        if recording.kind == Recording.Kind.TEMP:
            return "move"
    if recording.expires_at and recording.expires_at <= now:
        return "delete"
    return None


def settle(attempt_id):
    """보관할 녹음은 옮기고, 끝난 녹음은 지운다. 여러 번 불러도 결과가 같다. 실패하면 오류가 난다."""
    recording = Recording.objects.select_related("attempt").filter(attempt=attempt_id).first()
    if recording is None:
        return
    files = get_files()
    step = next_step(recording, timezone.now())
    if step == "move":
        try:
            move(files, recording)
        except FileNotFoundError:
            # 다른 작업이 먼저 옮기고 임시 파일까지 지웠으면 끝난 것이다.
            if not Recording.objects.filter(pk=recording.pk, kind=ORIGINAL).exists():
                raise
        recording.refresh_from_db()
    elif step == "delete" and is_still_over(recording):
        files.delete(recording.s3_key)
        Recording.objects.filter(pk=recording.pk, deleted_at=None).update(
            deleted_at=timezone.now()
        )
    if recording.cleanup_key:
        files.delete(recording.cleanup_key)
        Recording.objects.filter(pk=recording.pk).update(cleanup_key="")


def is_still_over(recording):
    """지우기 직전에 다시 확인한다. 만료되기 직전에 누른 "다시 분석"이 아직 저장되는 중일 수 있다.

    잠그고 확인한 뒤에는 "다시 분석"도 만료된 것을 보고 거절하므로, 지우는 동안 쓰이지 않는다.
    """
    with transaction.atomic():
        deletion.lock_user(recording.attempt.user)
        latest = Recording.objects.select_for_update().select_related("attempt").get(
            pk=recording.pk
        )
        return next_step(latest, timezone.now()) == "delete"


def move(files, recording):
    """복사하고 확인한 뒤에만 DB를 바꾼다. 임시 파일은 settle()이 지운다."""
    if deletion.has_started(recording.attempt.user):
        return
    source = recording.s3_key
    target = f"{ORIGINAL}/{source.partition('/')[2]}"
    # 앞에서 복사까지 하고 멈췄으면 다시 쓰지 않는다. 재생 중인 파일을 덮어쓰는 것도 막는다.
    expected = digest(files, source)
    if not files.exists(target) or digest(files, target) != expected:
        # 읽고 바로 닫는다. 윈도우는 열려 있는 파일을 다른 작업이 지우지 못한다. (크기는 audio.py가 제한)
        with files.open(source) as file:
            content = ContentFile(file.read())
        try:
            files.save(target, content)
        except FileExistsError:  # S3는 덮어쓰지 않는다. 다른 작업이 먼저 복사했는지 아래에서 확인한다.
            pass
        if digest(files, target) != expected:
            raise OSError("The copied recording is different.")

    with transaction.atomic():
        # 복사하는 동안 삭제가 시작됐거나 다른 작업이 먼저 옮겼을 수 있어 다시 확인한다.
        user = deletion.lock_user(recording.attempt.user)
        latest = Recording.objects.select_for_update().select_related("attempt").get(
            pk=recording.pk
        )
        allowed = not deletion.has_started(user) and next_step(latest, timezone.now()) == "move"
        if allowed:
            latest.kind = Recording.Kind.ORIGINAL
            latest.s3_key, latest.cleanup_key = target, source
            # TODO(PENDING): 보관 기간이 승인되면 만료 시각을 넣음. 그전에는 정하지 않음
            latest.expires_at = None
            latest.save(update_fields=["kind", "s3_key", "cleanup_key", "expires_at"])
    # 다른 작업이 먼저 보관한 파일이면 남긴다. 그 파일이 이미 지워졌으면 방금 만든 복사본도 지운다.
    if not allowed and (latest.s3_key != target or latest.deleted_at):
        files.delete(target)


def digest(files, key):
    with files.open(key) as file:
        return hashlib.file_digest(file, "sha256").digest()


# ----- 정기 정리. clear_recordings 명령이 쓴다 -----


def find_unsettled(now):
    """정리할 것이 남은 연습 번호. 녹음이 많아도 모두 읽지 않도록 next_step()의 조건을 DB에서 고른다."""
    analyzing = Q(attempt__status__in=[Status.QUEUED, Status.PROCESSING])
    done = Q(attempt__status=Status.COMPLETED) & (
        Q(attempt__save_original=False) | Q(kind=Recording.Kind.TEMP)
    )
    has_step = Q(deleted_at=None) & ~analyzing & (done | Q(expires_at__lte=now))
    rows = Recording.objects.filter(~Q(cleanup_key="") | has_step)
    return list(rows.values_list("attempt_id", flat=True))


def find_orphans(before, folders=(TEMP, SAVING, ORIGINAL)):
    """DB에 연결되지 않았고 before 이전에 저장한 파일의 위치"""
    files = storage.get()
    old = [key for folder in folders for key in files.find_old(folder, before)]
    # 파일 목록을 먼저 읽고 DB를 본다. 옮기는 중인 복사본도 남도록 폴더를 뺀 이름으로 비교한다.
    keys = Recording.objects.values_list("s3_key", "cleanup_key")
    used = {key.partition("/")[2] for pair in keys for key in pair}
    return [key for key in old if key.partition("/")[2] not in used]


def find_missing():
    """DB에는 남아 있다고 적혔는데 저장소에 없는 녹음의 연습 번호"""
    # DB를 먼저 읽는다. 그 뒤에 새로 저장한 녹음을 없다고 보지 않는다.
    rows = list(Recording.objects.filter(deleted_at=None).values_list("attempt_id", "s3_key"))
    files, now = storage.get(), timezone.now()
    saved = {key for folder in (TEMP, SAVING, ORIGINAL) for key in files.find_old(folder, now)}
    return [attempt_id for attempt_id, key in rows if key not in saved]


# ----- 재생 -----


# 저장소의 주소는 주소만 알면 누구나 열 수 있고, 발급한 뒤에는 취소할 수 없다. 그래서 화면에 주지 않는다.
# 서버의 주소를 주고, 재생 요청마다 로그인과 동의를 다시 확인한 뒤 서버가 파일을 보낸다.


def get_kept(user, attempt_id):
    """들을 수 있는 내 녹음. 들을 수 없는 까닭은 구분하지 않고 모두 404"""
    attempt = (
        Attempt.objects.filter(user=user, pk=attempt_id).select_related("recording").first()
    )
    if attempt is None or not can_play(attempt, timezone.now(), is_recording_withdrawn(user)):
        raise ApiError(404, "NOT_FOUND")
    return attempt.recording


@contextmanager
def report_missing():
    try:
        yield
    except FileNotFoundError:
        logger.error("A kept recording file is missing.")
        raise ApiError(404, "NOT_FOUND") from None


def get_play_url(user, attempt_id):
    """내 녹음을 5분 동안 들을 수 있는 서버 주소"""
    recording = get_kept(user, attempt_id)
    with report_missing():
        if not get_files().exists(recording.s3_key):
            raise FileNotFoundError
    token = signing.dumps([user.pk, str(attempt_id)], salt=PLAY_SALT)
    return {
        "url": f"/api/v1/practice/attempts/{attempt_id}/recording?{urlencode({'token': token})}",
        "expiresAt": timezone.now() + timedelta(seconds=URL_SECONDS),
    }


def read_kept(user, attempt_id, token, wanted):
    """위 주소로 온 요청에 보낼 (이름, 부분, 내용). wanted는 Range 헤더다.

    주소를 고쳤거나 5분이 지났거나 다른 회원의 주소면 404
    """
    try:
        allowed = signing.loads(token, salt=PLAY_SALT, max_age=URL_SECONDS)
    except signing.BadSignature:  # 시간이 지난 것도 여기에 들어간다.
        allowed = None
    if allowed != [user.pk, str(attempt_id)]:
        raise ApiError(404, "NOT_FOUND")
    recording = get_kept(user, attempt_id)
    files, name = get_files(), recording.s3_key
    with report_missing():
        part = audio.find_part(wanted, files.size(name))
        content = b"" if part.status == 416 else files.read_part(name, part.start, part.end)
    return name, part, content
