"""녹음 파일 확인 (docs/policies/backend.md 7장)

파일 이름과 브라우저가 알려 준 종류, 길이는 믿지 않고 내용을 직접 읽는다.
"""

import wave

from config.api import ApiError

MAX_MS = 60_000  # 확정된 기준. DB 제약과 같다.
# TODO(PENDING): 임시 값. 최대 크기가 확정되면 수정. 60초짜리 48kHz 스테레오 WAV(11.5MB)는 들어간다.
MAX_BYTES = 12 * 1024 * 1024
# 재생할 때 알려 주는 형식. 정하지 않으면 컴퓨터(윈도우 설정 등)마다 달라진다.
CONTENT_TYPES = {"wav": "audio/x-wav"}


def check(file):
    """받을 수 있는 녹음이면 (확장자, 길이 ms), 아니면 413이나 422

    TODO(PENDING): 지금은 WAV만 받는다. 녹음 형식과 길이를 재는 방법이 확정되면 추가
    """
    if file.size > MAX_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE")
    file.seek(0)
    milliseconds = measure_wav(file)
    file.seek(0)
    if milliseconds is None:
        raise ApiError(422, "INVALID_AUDIO")
    if milliseconds > MAX_MS:
        raise ApiError(422, "AUDIO_TOO_LONG")
    return "wav", milliseconds


def measure_wav(file):
    """길이(ms, 올림). 읽을 수 없거나 비어 있거나, 적힌 크기와 실제 크기가 다르면 None"""
    header = file.read(8)
    # 머리말에 짧게 적고 뒤에 더 붙인 파일을 거절한다.
    if header[:4] != b"RIFF" or int.from_bytes(header[4:], "little") + 8 != file.size:
        return None
    file.seek(0)
    try:
        with wave.open(file) as audio:
            rate, count = audio.getframerate(), audio.getnframes()
            size = audio.getnchannels() * audio.getsampwidth()
            if rate <= 0 or count <= 0 or len(audio.readframes(count)) != count * size:
                return None
    except (wave.Error, EOFError, ValueError):
        return None
    return -(-count * 1000 // rate)
