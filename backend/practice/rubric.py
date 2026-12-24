"""평가 기준과 분석 제한 (docs/policies/backend.md 6장)

TODO(PENDING): 아래 값은 모두 파일럿 제안이다. 샘플 녹음으로 확인한 뒤 확정한다.
점수가 달라지는 변경은 쓰던 버전을 고치지 않고 새 버전을 추가한다. 예전 기록은 다시 계산하지 않는다.
"""

from datetime import timedelta

# 새로 제출하거나 다시 분석하는 연습에 쓰는 버전
CURRENT = "v0.5-test"

# {버전: {항목: 비중(%)}}. 순서대로 저장한다.
WEIGHTS = {
    "v0.5-test": {
        "completeness": 30,
        "accuracy": 30,
        "structure": 15,
        "teaching": 15,
        "naturalness": 10,
    },
}

# 항목이 정해지기 전의 버전. 종합 점수도 평가 기능이 넘기고 모양만 확인하던 방식을 그대로 쓴다.
OLD_VERSIONS = {"v0.1-test"}

MAX_WAIT = timedelta(seconds=120)  # queued로 기다리는 시간
MAX_RUN = timedelta(seconds=180)  # processing인 시간. 서버의 자동 재시도도 들어간다.
MAX_RETRIES = 3  # 회원이 누르는 "다시 분석"


def get_overall(version, scores):
    """{항목: 점수}의 가중합. 마지막에 한 번만 반올림하고 0.5는 올린다.

    소수로 계산하면 0.5가 0.49999…가 될 수 있어 정수로만 계산한다.
    """
    weights = WEIGHTS[version]
    return (sum(scores[key] * weight for key, weight in weights.items()) + 50) // 100
