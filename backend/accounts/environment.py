"""이 서버가 개발인지 운영인지 (APP_ENV)

짐작하지 않는다. 표시가 없거나 다른 설정과 맞지 않으면 어느 쪽도 아닌 것으로 보고,
이메일(ses.py)과 Google 로그인(google_access.py)을 막는다.
"""

from django.conf import settings


def is_local():
    """내 컴퓨터. 서버에서는 DJANGO_DEBUG가 항상 False다."""
    return settings.DEBUG and not settings.APP_ENV


def get_environment():
    """dev나 production. 분명하지 않으면 None"""
    looks_like_dev = settings.DEBUG or settings.TEST_DATA_HOST or settings.TEST_DATA_DB
    if settings.APP_ENV == "dev" or (settings.APP_ENV == "production" and not looks_like_dev):
        return settings.APP_ENV
    return None
