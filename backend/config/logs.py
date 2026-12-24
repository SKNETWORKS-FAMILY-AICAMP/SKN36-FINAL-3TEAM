import logging
import re

QUERY = re.compile(r"\?.*?(?= HTTP/\d|$)", re.DOTALL)


class HideQuery(logging.Filter):
    """개발 서버의 요청 로그에서 주소의 ? 뒤를 지운다.

    Google이 돌려준 code와 state, 녹음을 들을 수 있는 임시 주소의 토큰이 터미널에 남지 않게 한다.
    """

    def filter(self, record):
        record.args = tuple(
            QUERY.sub("?...", value) if isinstance(value, str) else value for value in record.args
        )
        return True
