"""녹음 파일 저장소 (docs/policies/security.md 5장)

RECORDING_STORAGE가 local이면 내 컴퓨터(LocalStorage), s3이면 AWS(s3.py)에 저장한다.
쓰는 기능은 save, open, size, read_part, exists, delete, find_old뿐이다. 저장소의 주소는 화면에 보내지 않는다.
없는 파일을 열면 FileNotFoundError, S3에 연결할 수 없으면 s3.StorageUnavailable(503)이다.

    temp/이름      Feedback only를 고른 녹음. S3가 7일 뒤에 저절로 지운다. (정리가 멈췄을 때의 보조 수단)
    saving/이름    Save를 고른 녹음. 평가가 끝나면 original로 옮긴다. S3가 저절로 지우지 않는다.
    original/이름  평가가 완료돼 보관한 녹음
"""

import hashlib
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import connection

from config.api import ApiError


def get_db_folder(db=connection):
    """이 DB만 쓰는 폴더 이름. 다른 DB의 녹음을 "연결되지 않은 파일"로 보고 지우지 않게 나눈다.

    이름과 주소가 같아도 다시 만든 DB나 다른 PostgreSQL이면 달라지도록 PostgreSQL의 고유 번호를 함께 쓴다.
    S3에서는 폴더를 나누지 않고, 버킷이 이 DB의 것인지 확인하는 데 쓴다. (bucket_owner.py)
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

    def read_part(self, name, start, end):
        """start부터 end까지(end 포함)의 내용"""
        with self.open(name) as file:
            file.seek(start)
            return file.read(end - start + 1)

    def delete(self, name):
        wait_for_file(super().delete, name)

    def find_old(self, folder, before):
        """folder에서 before 이전에 저장한 파일의 이름"""
        old = []
        for path in Path(self.path(folder)).glob("*"):
            try:
                saved_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
            except FileNotFoundError:  # 목록을 읽는 사이에 지워졌다.
                continue
            if saved_at <= before:
                old.append(f"{folder}/{path.name}")
        return old


def is_ready():
    """local은 내 컴퓨터(DEBUG=True)에서만, s3는 서버(DEBUG=False)에서만 쓴다."""
    return settings.RECORDING_STORAGE == ("local" if settings.DEBUG else "s3")


def get():
    """정해지지 않았거나 환경에 맞지 않으면 503. 다른 곳에 대신 저장하지 않는다."""
    if not is_ready():
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Recording storage is not set up.")
    if settings.RECORDING_STORAGE == "local":
        return LocalStorage()
    from .s3 import get_bucket  # AWS 도구는 S3를 쓰는 서버에서만 불러온다.

    return get_bucket(settings.RECORDING_BUCKET)
