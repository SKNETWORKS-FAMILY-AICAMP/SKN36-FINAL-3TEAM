"""녹음 파일 저장소 (docs/policies/security.md 5장)

저장소는 Django의 Storage 방식을 따른다. 쓰는 기능은 save, open, exists, delete, listdir,
get_modified_time, url(이름, expire=초)뿐이다. S3도 이 일곱 가지가 되는 클래스를 get()에서
돌려주면 나머지 코드는 바꾸지 않아도 된다.

    temp/이름      분석을 기다리는 파일
    original/이름  회원이 저장을 골라 보관한 파일
"""

import hashlib
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.core.files.storage import FileSystemStorage
from django.db import connection

from config.api import ApiError

SALT = "practice.recording"
LOCAL_URL = "/api/v1/dev/recordings"


def get_db_folder(db=connection):
    """이 DB만 쓰는 폴더 이름. 다른 DB의 녹음을 "연결되지 않은 파일"로 보고 지우지 않게 나눈다.

    이름과 주소가 같아도 다시 만든 DB나 다른 PostgreSQL이면 달라지도록 PostgreSQL의 고유 번호를 함께 쓴다.
    """
    with db.cursor() as cursor:
        cursor.execute(
            "SELECT system_identifier,"
            " (SELECT oid FROM pg_database WHERE datname = current_database())"
            " FROM pg_control_system()"
        )
        numbers = cursor.fetchone()
    parts = [db.settings_dict["HOST"], db.settings_dict["PORT"], *numbers]
    return "db-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:16]


def wait_for_file(job, *args):
    """윈도우는 다른 작업이 열어 둔 파일을 바꾸거나 지우지 못하므로, 닫힐 때까지 1초쯤 기다린다."""
    for _ in range(50 if os.name == "nt" else 0):
        try:
            return job(*args)
        except PermissionError:
            time.sleep(0.02)
    return job(*args)


class LocalStorage(FileSystemStorage):
    """개발용. RECORDING_DIR 안의 이 DB 폴더에 저장한다. 폴더 밖의 이름은 Django가 거절한다."""

    def __init__(self):
        location = Path(settings.RECORDING_DIR) / get_db_folder()
        super().__init__(location=location, allow_overwrite=True)

    def _save(self, name, content):
        """다 쓴 뒤에 이름을 바꾼다. S3처럼 쓰는 중인 파일은 보이지 않고, 겹쳐 써도 깨지지 않는다."""
        part = f"{name}.{secrets.token_hex(4)}.part"
        try:
            super()._save(part, content)
            wait_for_file(os.replace, self.path(part), self.path(name))
        except Exception:
            self.delete(part)
            raise
        return name

    def _open(self, name, mode="rb"):
        return wait_for_file(super()._open, name, mode)

    def delete(self, name):
        wait_for_file(super().delete, name)

    def url(self, name, expire):
        """expire초 동안 열리는 주소. S3의 임시 주소처럼 주소를 아는 사람은 그동안 열 수 있다."""
        token = signing.dumps({"name": name, "seconds": expire}, salt=SALT)
        return f"{LOCAL_URL}?{urlencode({'token': token})}"


def read_token(token):
    """위 주소의 토큰에서 파일 이름을 꺼낸다. 고쳤거나 시간이 지났으면 None"""
    try:
        seconds = signing.loads(token, salt=SALT)["seconds"]
        return signing.loads(token, salt=SALT, max_age=seconds)["name"]
    except signing.BadSignature:  # 시간이 지난 것도 여기에 들어간다.
        return None


def is_ready():
    # TODO(PENDING): S3는 AWS 권한과 패키지가 승인되면 추가
    return settings.RECORDING_STORAGE == "local" and settings.DEBUG


def get():
    """정해지지 않았거나 운영에서 local을 골랐으면 503. 다른 곳에 대신 저장하지 않는다."""
    if not is_ready():
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Recording storage is not set up.")
    return LocalStorage()
