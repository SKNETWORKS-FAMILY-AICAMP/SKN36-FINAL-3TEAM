"""S3 버킷이 지금 DB의 것인지 확인한다 (docs/policies/security.md 5장)

RDS를 백업에서 복원했거나 다른 DB에 잘못 연결하면 이런 일이 생긴다.
- 정리: 멀쩡한 녹음이 "DB에 없는 파일"로 보여 지워진다.
- 저장: 다른 DB의 버킷에 넣은 녹음을, 그 DB의 정리가 하루 뒤에 지운다.
- 재생: 복원한 DB에는 그 뒤의 동의 철회와 탈퇴 요청이 없어, 막았던 녹음이 다시 열린다.
그래서 버킷의 database.json에 적힌 DB와 다르면 모두 멈추고, 사람이 확인할 때까지 기다린다.
내 컴퓨터의 저장소는 DB마다 폴더가 달라서 확인하지 않는다.
"""

import json
import logging
import secrets
import time

from config.api import ApiError

from . import storage
from .models import Recording

logger = logging.getLogger(__name__)

NAME = "database.json"
CHECK_SECONDS = 60  # 저장과 재생에서 맞는 것을 확인했으면 이 시간 동안은 다시 묻지 않는다.
_good_until = {}


class WrongDatabase(Exception):
    pass


def require(files, find_unknown):
    """저장, 재생, 이동, 삭제를 하기 전에 부른다. 이 DB의 버킷이 아니면 503"""
    if time.monotonic() < _good_until.get(files.bucket_name, 0):
        return
    try:
        # 저장하는 중인 연습이 "마지막 연습"으로 적히지 않도록 여기서는 적지 않는다.
        check(files, find_unknown, update=False)
    except WrongDatabase:
        logger.error("Recording storage was refused: the bucket belongs to another database.")
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE") from None
    _good_until[files.bucket_name] = time.monotonic() + CHECK_SECONDS


def check(files, find_unknown, update=True):
    """이 DB의 버킷이 아니면 WrongDatabase. find_unknown()은 버킷에 있지만 DB에 없는 파일을 찾는다.

    1. 다른 DB: PostgreSQL의 고유 번호, 주소, 이름 중 하나가 다르다. RDS를 복원하면 주소가 달라진다.
    2. 과거로 돌아간 DB: 주소를 예전 것으로 바꿔도, 마지막에 확인한 연습이 DB에 없으면 드러난다.

    TODO(PENDING): 탈퇴한 회원의 연습 줄을 지우는 기능을 만들면, 지운 뒤 connect()로 마지막 연습을 다시 적음
    """
    found = read(files) or connect_first(files, find_unknown)
    database, latest, version = found
    if not database:
        raise WrongDatabase("DB를 복원하려고 연결을 끊어 두었습니다.")
    if database != storage.get_db_folder():
        raise WrongDatabase("이 버킷은 다른 DB의 것입니다.")
    if latest and not Recording.objects.filter(attempt_id=latest).exists():
        raise WrongDatabase("DB가 마지막으로 확인한 때보다 과거로 돌아갔습니다.")
    if update and latest != get_latest():
        try:
            connect(files, IfMatch=version)
        except FileExistsError:  # 그사이 사람이 다른 DB에 연결했을 수 있어 덮어쓰지 않는다.
            raise WrongDatabase("확인하는 동안 다른 작업이 연결 표시를 바꿨습니다.") from None


def read(files):
    """(DB, 마지막 연습, 이 표시의 버전). 없으면 None"""
    try:
        body, answer = files.fetch(NAME)
    except FileNotFoundError:
        return None
    try:
        saved = json.loads(body)
        return saved["database"], saved["latest"], answer["ETag"]
    except (ValueError, KeyError, TypeError):
        raise WrongDatabase(f"버킷의 {NAME}을 읽을 수 없습니다.") from None


def connect_first(files, find_unknown):
    """처음이면 모르는 파일이 하나도 없을 때만 저절로 연결한다. 두 DB가 동시에 와도 하나만 연결된다."""
    if not find_unknown():
        try:
            connect(files, IfNoneMatch="*")
        except FileExistsError:
            pass
    # 방금 다른 요청이 먼저 연결하고 녹음을 저장했을 수도 있어 다시 읽는다.
    found = read(files)
    if found is None:
        raise WrongDatabase("이 버킷에 연결한 DB가 없는데, DB에 없는 파일이 있습니다.")
    return found


def connect(files, **condition):
    """이 버킷을 지금 DB의 것으로 적는다."""
    values = {
        "database": storage.get_db_folder(),
        "latest": get_latest(),
        # S3는 내용이 같으면 버전(ETag)도 같다. 쓸 때마다 달라지게 해서 겹쳐 쓴 것을 알아챈다.
        "id": secrets.token_hex(8),
    }
    files.put(NAME, json.dumps(values).encode(), **condition)


def disconnect(files):
    """DB를 복원하기 전에 연결을 끊는다. 다시 connect()할 때까지 어느 DB도 이 버킷을 쓸 수 없다.

    주소가 그대로이고 사라진 녹음이 없으면 check()가 복원을 알아채지 못한다. DB가 고장 나도 되도록 DB를 읽지 않는다.
    S3가 직접 하는 temp/의 7일 규칙은 멈추지 않는다.
    """
    values = {"database": "", "latest": None, "id": secrets.token_hex(8)}
    files.put(NAME, json.dumps(values).encode())


def get_latest():
    """가장 최근 녹음의 연습 번호. 없으면 None"""
    found = Recording.objects.order_by("-attempt__created_at", "-pk").values_list("attempt_id", flat=True)
    return str(found[0]) if found[:1] else None
