"""이메일 발송 (docs/policies/security.md 7장)

보내는 방법은 .env의 EMAIL_SENDER로 고른다. 정하지 않았거나 설정이 빠졌으면 보내지 않는다.
"""

from django.conf import settings
from django.core.mail import send_mail

SUBJECT = {
    "en": "Your verification code",
    "ko": "본인 확인 코드",
    "zh": "您的验证码",
}
# 코드와 안내만 적는다. 이름과 연습 기록은 넣지 않는다.
BODY = {
    "en": "Your code to request account deletion is {code}.\n"
    "It works for 5 minutes. If you did not ask for it, ignore this email.",
    "ko": "탈퇴 본인 확인 코드는 {code}입니다.\n"
    "5분 동안 쓸 수 있습니다. 요청하지 않았다면 이 메일을 무시하세요.",
    "zh": "您的注销账号验证码是 {code}。\n有效期为 5 分钟。如果不是您本人的请求，请忽略此邮件。",
}


def is_ready():
    if settings.EMAIL_SENDER == "console":
        return settings.DEBUG  # 터미널에 코드가 나오므로 개발 환경에서만 쓴다.
    if settings.EMAIL_SENDER == "smtp":
        return all(
            [
                settings.EMAIL_HOST,
                settings.EMAIL_HOST_USER,
                settings.EMAIL_HOST_PASSWORD,
                settings.DEFAULT_FROM_EMAIL,
            ]
        )
    return False


def send_deletion_code(email, code, language):
    """보내지 못하면 오류가 난다. 오류 내용에 주소가 들어 있을 수 있어 로그에 그대로 남기지 않는다."""
    send_mail(SUBJECT[language], BODY[language].format(code=code), None, [email])
