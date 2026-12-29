"""AWS SES 시드니 리전으로 이메일을 보낸다 (docs/policies/security.md 7장)

비밀번호나 키는 없다. 서버의 IAM 역할이 주는 임시 자격 증명을 쓴다 (infra/aws/06-email.yaml).
EMAIL_ALLOWED_RECIPIENTS에 적은 주소에만 보낸다. 비어 있으면 아무에게도 보내지 않는다.
개발인지 운영인지(APP_ENV) 분명하지 않을 때도 보내지 않는다.
"""

import functools

import boto3
from botocore.config import Config
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    CredentialRetrievalError,
    NoCredentialsError,
    PartialCredentialsError,
)
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

from .environment import get_environment

EVERYONE = ["*"]
# SES가 받지 않은 까닭 중, 설정이나 계정을 고치기 전에는 다시 해도 되지 않는 것
REFUSED = {
    "AccountSuspendedException",
    "BadRequestException",
    "MailFromDomainNotVerifiedException",
    "MessageRejected",  # Sandbox에서 인증하지 않은 주소로 보낼 때도 이 오류다.
    "NotFoundException",
    "SendingPausedException",
}


class EmailUnavailable(Exception):
    """SES에 연결할 수 없거나, 바쁘거나, 한도를 넘었다. 나중에 다시 하면 될 수 있다."""


class EmailDenied(Exception):
    """서버에 권한이 없다. 06-email.yaml의 권한과 발신 주소를 확인한다."""


class EmailRefused(Exception):
    """SES가 받지 않았다. 주소 인증, Sandbox, 계정 상태를 확인한다."""


class EnvironmentUnclear(Exception):
    """APP_ENV가 없거나 틀렸거나, 테스트 데이터 설정과 맞지 않는다."""


class RecipientNotAllowed(Exception):
    """EMAIL_ALLOWED_RECIPIENTS에 없는 주소"""


def allows_everyone():
    """운영에서만 모든 회원에게 보낼 수 있다. 개발에서는 *를 적어도 보내지 않는다."""
    return settings.EMAIL_ALLOWED_RECIPIENTS == EVERYONE and get_environment() == "production"


def can_send_to(address):
    if get_environment() is None:
        return False
    allowed = {item.lower() for item in settings.EMAIL_ALLOWED_RECIPIENTS}
    return allows_everyone() or address.lower() in allowed


def is_ready():
    has_recipients = any("@" in item for item in settings.EMAIL_ALLOWED_RECIPIENTS)
    return bool(get_environment() and settings.DEFAULT_FROM_EMAIL) and (allows_everyone() or has_recipients)


@functools.cache
def get_client():
    return boto3.client(
        "sesv2",
        region_name=settings.EMAIL_REGION,
        # 답이 늦을 때 다시 보내면 같은 메일이 두 번 갈 수 있어 한 번만 보낸다.
        config=Config(connect_timeout=3, read_timeout=10, retries={"mode": "standard", "total_max_attempts": 1}),
    )


class EmailBackend(BaseEmailBackend):
    """제목과 글만 있는 메일을 보낸다. Django의 sendtestemail 명령도 여기를 거치므로 같은 제한을 받는다."""

    def send_messages(self, messages):
        for message in messages:
            self.send(message)
        return len(messages)

    def send(self, message):
        if message.cc or message.bcc or message.attachments or getattr(message, "alternatives", None):
            raise NotImplementedError("Only plain text to direct recipients.")
        if get_environment() is None:
            raise EnvironmentUnclear
        if not message.to or not all(map(can_send_to, message.to)):
            raise RecipientNotAllowed
        # 오류 문구에는 주소가 들어 있을 수 있어 종류만 넘긴다.
        try:
            get_client().send_email(
                FromEmailAddress=message.from_email,
                Destination={"ToAddresses": message.to},
                Content={
                    "Simple": {
                        "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": message.body, "Charset": "UTF-8"}},
                    }
                },
            )
        except ClientError as error:
            if error.response["ResponseMetadata"].get("HTTPStatusCode") in (401, 403):
                raise EmailDenied from None
            if error.response["Error"]["Code"] in REFUSED:
                raise EmailRefused from None
            raise EmailUnavailable from None
        except (NoCredentialsError, PartialCredentialsError, CredentialRetrievalError):
            raise EmailDenied from None
        except BotoCoreError:  # 연결 실패, 시간 초과
            raise EmailUnavailable from None
