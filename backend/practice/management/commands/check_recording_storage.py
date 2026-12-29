import secrets
import urllib.error
import urllib.request

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from practice import bucket_owner, storage
from practice.recordings import ORIGINAL, SAVING, TEMP, find_orphans
from practice.s3 import StorageDenied

CONTENT = b"[TEST ONLY] recording storage check"


class Command(BaseCommand):
    help = "서버에서 실제 S3에 확인용 파일을 저장하고 지워 봅니다. 회원의 녹음은 읽지도 바꾸지도 않습니다."

    def handle(self, *args, **options):
        if settings.RECORDING_STORAGE != "s3" or not storage.is_ready():
            raise CommandError("RECORDING_STORAGE is not s3. Run this on the server.")
        files, name = storage.get(), f"{TEMP}/check-{secrets.token_hex(8)}.txt"
        other = f"check-{secrets.token_hex(8)}.txt"
        address = f"https://{settings.RECORDING_BUCKET}.s3.{settings.RECORDING_REGION}.amazonaws.com/{name}"
        checks = [
            ("This database owns the bucket", lambda: owns(files)),
            ("A missing file is not an error", lambda: not files.exists(name)),
            ("Save", lambda: files.save(name, ContentFile(CONTENT)) == name),
            ("Read", lambda: files.open(name).read() == CONTENT),
            ("Encrypted", lambda: is_encrypted(files, name)),
            ("The same name is not overwritten", lambda: is_kept(files, name)),
            ("List", lambda: name in files.find_old(TEMP, timezone.now() + timezone.timedelta(minutes=5))),
            ("Without a login it is refused", lambda: is_refused(address)),
            ("The other folders can be used", lambda: all(can_use(files, folder) for folder in [SAVING, ORIGINAL])),
            ("Writing outside the recording folders is refused", lambda: is_denied(files, other)),
            ("Delete", lambda: files.delete(name) is None and not files.exists(name)),
        ]
        failed = 0
        try:
            for title, check in checks:
                try:
                    result = "OK" if check() else "FAILED"
                except Exception as error:  # 하나가 실패해도 나머지를 확인한다.
                    result = f"FAILED ({type(error).__name__})"
                failed += result != "OK"
                self.stdout.write(f"{title}: {result}")
        finally:
            files.delete(name)
        if failed:
            raise CommandError(f"{failed} checks did not pass. See infra/aws/README.md.")
        self.stdout.write("All checks passed.")


def owns(files):
    bucket_owner.check(files, lambda: find_orphans(timezone.now()), update=False)
    return True


def can_use(files, folder):
    name = f"{folder}/check-{secrets.token_hex(8)}.txt"
    try:
        files.save(name, ContentFile(CONTENT))
        return files.open(name).read() == CONTENT
    finally:
        files.delete(name)


def is_encrypted(files, name):
    found = files.client.head_object(Bucket=files.bucket_name, Key=name)
    return found.get("ServerSideEncryption") == "AES256"


def is_kept(files, name):
    try:
        files.save(name, ContentFile(b"changed"))
    except FileExistsError:
        return files.open(name).read() == CONTENT
    return False


def is_denied(files, name):
    try:
        files.save(name, ContentFile(CONTENT))
    except StorageDenied:
        return True
    files.delete(name)
    return False


def is_refused(url):
    """로그인하지 않고 열었을 때 S3가 403으로 거절하는지"""
    try:
        with urllib.request.urlopen(url, timeout=10):
            return False
    except urllib.error.HTTPError as error:
        return error.code == 403
