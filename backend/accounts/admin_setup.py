"""관리자 등록 명령이 함께 쓰는 입력과 화면 (docs/policies/security.md 2장)

OTP 등록 키와 QR은 이 명령을 실행한 터미널에만 한 번 보여 준다. 로그, 파일, API로는 내보내지 않는다.
"""

import base64
import os
import shutil
import sys
from urllib.parse import quote

import segno
from django.core.management.base import BaseCommand, CommandError

from . import admin_otp
from .admin_auth import find_admin

MAX_TRIES = 5
SERVICE = "United Pilates AI"  # 인증 앱에 보일 서비스 이름
NAME_LENGTH = 20  # 이름이 길면 QR이 커져서 QR에는 앞부분만 넣는다.


def is_private_terminal():
    """입력과 출력이 모두 터미널인지. 파일이나 다른 프로그램으로 넘기면 거짓"""
    return sys.stdin.isatty() and sys.stdout.isatty()


def clear_screen():
    """지금 화면과 위로 올려 볼 수 있는 내용을 지운다. 녹화나 따로 저장한 기록은 지우지 못한다."""
    if os.name == "nt":
        os.system("cls")  # 이 뒤부터 윈도우도 아래 문자를 알아듣는다.
    sys.stdout.write("\033[H\033[2J\033[3J")
    sys.stdout.flush()


def make_uri(name, secret):
    """인증 앱이 읽는 등록 주소. 번호 6자리, 30초, SHA1은 앱의 기본값이라 적지 않는다."""
    label = quote(f"{SERVICE}:{name[:NAME_LENGTH].replace(':', ' ')}", safe=":")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(SERVICE)}"


def draw_qr(uri):
    """QR을 터미널에 쓸 글로 바꾼다. 글자 한 칸(▀)에 위아래 두 점을 넣는다. 파일로 만들지 않는다."""
    rows = [list(row) for row in segno.make(uri, error="l", micro=False).matrix_iter(border=4)]
    if len(rows) % 2:
        rows.append([0] * len(rows[0]))  # 아래 여백
    lines = []
    for upper, lower in zip(rows[::2], rows[1::2], strict=True):
        # 창의 배경색과 관계없이 흰 바탕에 검은 점으로 그린다. 검정은 16, 흰색은 231
        cells = [
            f"\033[38;5;{16 if up else 231};48;5;{16 if down else 231}m▀"
            for up, down in zip(upper, lower, strict=True)
        ]
        lines.append("".join(cells) + "\033[0m")
    return "\n".join(lines), len(rows[0])


def get_encoding():
    return sys.stdout.encoding or "ascii"


def can_draw(width):
    """줄이 넘어가면 QR이 깨지므로 창의 너비와 글자를 확인한다."""
    try:
        "▀".encode(get_encoding())
    except UnicodeEncodeError:
        return False
    return shutil.get_terminal_size().columns > width


class AdminCommand(BaseCommand):
    """관리자 계정을 다루는 명령. 이메일은 명령 기록에 남지 않게 실행한 뒤에 묻는다."""

    needs_key = True  # OTP 등록 키를 보여 주는 명령인지

    def execute(self, *args, **options):
        if not is_private_terminal():
            raise CommandError(
                "터미널에서 직접 실행하세요. 결과를 파일이나 다른 프로그램으로 넘길 수 없습니다."
            )
        if self.needs_key:
            try:
                admin_otp.get_cipher()
            except admin_otp.KeyUnavailable:
                raise CommandError(
                    "OTP_ENCRYPTION_KEYS가 없거나 틀렸습니다. backend/README.md를 보고 .env에 적으세요."
                ) from None
        try:
            return super().execute(*args, **options)
        except (KeyboardInterrupt, EOFError):
            raise CommandError("중단했습니다.") from None

    def confirm(self, question):
        if input(f"{question} (yes 입력): ").strip() != "yes":
            raise CommandError("중단했습니다. 아무것도 바꾸지 않았습니다.")

    def ask_admin(self):
        admin = find_admin(input("관리자 이메일: ").strip())
        if admin is None:
            raise CommandError("그 이메일의 관리자가 없습니다.")
        return admin

    def confirm_private(self):
        self.confirm("화면 공유, 녹화, 터미널 기록(Start-Transcript)을 모두 껐나요?")

    def show_new_key(self, name):
        """새 키를 보여 주고, 인증 앱의 번호가 맞으면 (키, 번호의 순서)를 돌려준다. 저장은 하지 않는다."""
        key = admin_otp.new_key()
        text = base64.b32encode(key).decode()
        try:
            print("\n인증 앱에 등록하세요. 아래 QR과 키는 다시 볼 수 없습니다.\n")
            print("[방법 1] 인증 앱에서 'QR 코드 스캔'을 고르고 맨 아래의 QR을 찍습니다.")
            print("[방법 2] 스캔할 수 없으면 '설정 키 입력'을 고르고 아래처럼 적습니다.")
            print(f"  계정 이름: {SERVICE} ({name})")
            print("  종류: 시간 기준")
            print("  키 (아래 한 줄을 그대로 복사):")
            print(f"{text}\n")  # 앱에 붙여 넣을 때 오류가 나지 않게 공백 없이 32자로 쓴다.
            self.show_qr(make_uri(name, text))
            for _ in range(MAX_TRIES):
                code = input("인증 앱에 나온 6자리: ").strip()
                if code.isascii() and code.isdigit() and len(code) == 6:
                    step = admin_otp.find_step(key, code)
                    if step is not None:
                        return key, step
                print("맞지 않습니다. 휴대폰의 시계가 자동으로 맞춰져 있는지 확인하세요.")
        finally:
            clear_screen()  # 실패하거나 중단해도 키를 화면에서 지운다.
        raise CommandError("번호가 맞지 않아 등록하지 않았습니다. 인증 앱에서 방금 만든 항목을 지우세요.")

    def show_qr(self, uri):
        qr, width = draw_qr(uri)
        if not can_draw(width):
            print(f"창이 좁거나 이 터미널에서는 QR을 그릴 수 없습니다. (너비 {width + 1}칸 필요) 방법 2로 등록하세요.\n")
            return
        if os.name == "nt":
            os.system("")  # 이 뒤부터 윈도우의 PowerShell 창도 색 문자를 알아듣는다.
        print(qr)
        print("QR이 잘려 보이면 창을 키우거나 글자를 작게 하세요. (Ctrl + 마우스 휠)\n")
