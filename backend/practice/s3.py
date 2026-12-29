"""녹음을 저장하는 S3 (docs/policies/security.md 5장)

버킷은 환경마다 하나이고 DB 하나만 쓴다. 비밀 키는 적지 않는다. 서버의 IAM 역할이 주는 임시 자격 증명을 쓴다.
"""

import functools
import logging
from contextlib import contextmanager

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.core.files.base import ContentFile
from storages.backends.s3 import S3Storage

from config.api import ApiError

logger = logging.getLogger(__name__)


class StorageUnavailable(ApiError):
    """S3에 연결할 수 없거나 S3가 답하지 못했다."""

    def __init__(self):
        super().__init__(503, "TEMPORARILY_UNAVAILABLE")


class StorageDenied(StorageUnavailable):
    """서버에 권한이 없다. 다시 해도 되지 않으므로 IAM과 버킷 정책을 고쳐야 한다."""


@contextmanager
def convert_errors():
    """S3의 오류를 파일 오류와 503으로 바꾼다. 로그에는 종류만 남긴다. 파일 이름은 남기지 않는다."""
    try:
        yield
    except ClientError as error:
        status = error.response["ResponseMetadata"]["HTTPStatusCode"]
        code = error.response["Error"]["Code"]
        if code in ("404", "NoSuchKey"):  # NoSuchBucket은 파일이 없는 것이 아니라 설정이 틀린 것이다.
            raise FileNotFoundError from None
        if status in (409, 412):  # 같은 이름의 파일이 이미 있거나, 읽은 뒤에 바뀌었거나, 동시에 쓰는 중
            raise FileExistsError from None
        kind = StorageDenied if status in (401, 403) else StorageUnavailable
        logger.error("Recording storage failed: %s", kind)
        raise kind() from None
    except BotoCoreError:  # 연결 실패, 시간 초과, 자격 증명 없음
        logger.error("Recording storage failed: %s", StorageUnavailable)
        raise StorageUnavailable() from None


class RecordingBucket(S3Storage):
    """연결과 이름 확인은 django-storages가 한다. 오류 구분과 덮어쓰기 방지만 여기서 정한다."""

    @property
    def client(self):
        return self.connection.meta.client  # 스레드마다 따로 만든다.

    def _save(self, name, content):
        """같은 이름이 있으면 덮어쓰지 않고 FileExistsError. S3는 다 받은 뒤에만 파일을 보여 준다."""
        content.seek(0)
        data = content.read()
        try:
            self.put(name, data, IfNoneMatch="*")
        except FileExistsError:
            # 저장은 됐는데 답을 받지 못해 다시 보낸 것일 수 있다. 내용까지 같을 때만 저장된 것으로 본다.
            if not self.exists(name) or self.fetch(name)[0] != data:
                raise
        return name

    def put(self, name, data, **options):
        with convert_errors():
            self.client.put_object(Bucket=self.bucket_name, Key=name, Body=data, **options)

    def fetch(self, name, **options):
        """(내용, S3의 답)"""
        with convert_errors():
            found = self.client.get_object(Bucket=self.bucket_name, Key=name, **options)
            return found["Body"].read(), found

    def _open(self, name, mode="rb"):
        """모두 읽어서 돌려준다. 녹음은 12MiB까지만 저장된다. (audio.py)"""
        return ContentFile(self.fetch(name)[0])

    def read_part(self, name, start, end):
        """start부터 end까지(end 포함)만 S3에서 받는다."""
        return self.fetch(name, Range=f"bytes={start}-{end}")[0]

    def size(self, name):
        with convert_errors():
            return self.client.head_object(Bucket=self.bucket_name, Key=name)["ContentLength"]

    def exists(self, name):
        try:
            self.size(name)
        except FileNotFoundError:
            return False
        return True

    def delete(self, name):
        with convert_errors():  # 없는 파일을 지워도 오류가 아니다.
            self.client.delete_object(Bucket=self.bucket_name, Key=name)

    def find_old(self, folder, before):
        """folder에서 before 이전에 저장한 파일의 이름. S3에는 폴더가 없고 이름의 앞부분일 뿐이다."""
        with convert_errors():
            pages = self.client.get_paginator("list_objects_v2").paginate(
                Bucket=self.bucket_name, Prefix=f"{folder}/"
            )
            files = [file for page in pages for file in page.get("Contents", [])]
        return [file["Key"] for file in files if file["LastModified"] <= before]


@functools.cache
def get_bucket(name):
    """연결을 다시 쓰도록 하나만 만든다."""
    return RecordingBucket(
        bucket_name=name,
        region_name=settings.RECORDING_REGION,
        client_config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "virtual"},
            # S3가 답하지 않아도 요청 하나가 서버의 스레드를 오래 잡지 않게 한다.
            connect_timeout=3,
            read_timeout=10,
            retries={"mode": "standard", "total_max_attempts": 2},
        ),
    )
