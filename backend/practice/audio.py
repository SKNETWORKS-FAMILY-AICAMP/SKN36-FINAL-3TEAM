"""녹음 파일 확인 (docs/policies/backend.md 7장)

파일 이름과 브라우저가 알려 준 종류, 길이는 믿지 않고 내용을 직접 읽는다.
"""

import re
import wave
from typing import NamedTuple

from django.http import HttpResponse

from config.api import ApiError

MAX_MS = 120_000  # 확정된 기준. DB 제약(models.py)도 이 값을 쓰므로, 바꾸면 새 마이그레이션이 필요하다.
# 12MiB = 12,582,912바이트. 12MB(12,000,000바이트)가 아니다. 아래 형식의 120초 녹음은 약 3.84MB다.
MAX_BYTES = 12 * 1024 * 1024
# 새로 제출하는 녹음의 형식: 16kHz, 모노, 16비트(2바이트) PCM WAV. 이미 저장한 녹음은 다시 확인하지 않는다.
RATE, CHANNELS, SAMPLE_BYTES = 16_000, 1, 2
# 재생할 때 알려 주는 형식. 정하지 않으면 컴퓨터(윈도우 설정 등)마다 달라진다.
CONTENT_TYPES = {"wav": "audio/x-wav"}


def check(file):
    """받을 수 있는 녹음이면 (확장자, 길이 ms), 아니면 413이나 422"""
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
    """길이(ms, 올림). 형식이 다르거나, 읽을 수 없거나, 비었거나, 적힌 크기와 실제 크기가 다르면 None"""
    header = file.read(8)
    # 머리말에 짧게 적고 뒤에 더 붙인 파일을 거절한다.
    if header[:4] != b"RIFF" or int.from_bytes(header[4:], "little") + 8 != file.size:
        return None
    file.seek(0)
    try:
        # Django는 2.5MiB(약 82초)가 넘는 업로드를 rb+로 연 임시 파일로 준다. "rb"를 적지 않으면 읽지 못한다.
        with wave.open(file, "rb") as audio:
            found = audio.getframerate(), audio.getnchannels(), audio.getsampwidth()
            count = audio.getnframes()
            if found != (RATE, CHANNELS, SAMPLE_BYTES) or count <= 0:
                return None
            if len(audio.readframes(count)) != count * CHANNELS * SAMPLE_BYTES:
                return None
    except (wave.Error, EOFError, ValueError):
        return None
    return -(-count * 1000 // RATE)


class Part(NamedTuple):
    """보낼 부분. start부터 end까지(end 포함)"""

    status: int
    start: int
    end: int
    size: int


def find_part(wanted, size):
    """Range 헤더가 가리키는 부분. 읽을 수 없는 헤더면 전체(200), 파일보다 뒤를 달라고 하면 416

    Safari는 부분 요청(206)에 답하지 않으면 재생하지 않는다.
    """
    whole = Part(200, 0, size - 1, size)
    found = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", wanted, re.ASCII)
    if not found or not any(found.groups()):  # 여러 부분을 한꺼번에 요청하면 전체를 보낸다.
        return whole
    first, last = found.groups()
    start = int(first) if first else max(size - int(last), 0)  # bytes=-5는 마지막 5바이트
    end = min(int(last), size - 1) if first and last else size - 1
    if first and last and int(last) < start:  # 틀린 범위는 무시하고 전체를 보낸다.
        return whole
    return Part(416 if start >= size else 206, start, end, size)


def respond(name, part, content):
    """녹음을 보내는 응답"""
    headers = {"Accept-Ranges": "bytes"}
    if part.status == 416:
        return HttpResponse(status=416, headers={"Content-Range": f"bytes */{part.size}"})
    if part.status == 206:
        headers["Content-Range"] = f"bytes {part.start}-{part.end}/{part.size}"
    kind = CONTENT_TYPES[name.rpartition(".")[2]]
    return HttpResponse(content, content_type=kind, status=part.status, headers=headers)
