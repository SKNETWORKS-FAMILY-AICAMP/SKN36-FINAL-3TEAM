from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.core.validators import validate_email
from django.db import transaction
from django.utils.crypto import get_random_string

from accounts import admin_log, admin_otp
from accounts.admin_auth import find_admin
from accounts.admin_setup import AdminCommand
from accounts.models import User


class Command(AdminCommand):
    help = "관리자 계정을 만들고 OTP를 등록합니다. OTP 등록 키는 이 터미널에 한 번만 나옵니다."

    def handle(self, *args, **options):
        self.confirm_private()
        email = input("이메일: ").strip()
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError("이메일 형식이 아닙니다.") from None
        self.refuse_existing(email)
        name = input("화면에 보일 이름: ").strip()
        if not name or len(name) > 150:
            raise CommandError("이름은 1~150자로 적으세요.")
        # 아이디는 UP 회원과 겹치지 않는 임의의 값. 관리자는 이메일로 로그인한다.
        username = f"admin-{get_random_string(12)}"
        admin = User(username=username, email=email, first_name=name, is_staff=True)
        self.set_password(admin)

        key, step = self.show_new_key(name)
        # 번호를 확인한 뒤에 계정과 OTP를 한 번에 저장한다. 중간에 멈추면 아무것도 남지 않는다.
        with transaction.atomic():
            self.refuse_existing(email)
            admin.save()
            admin_otp.register(admin, key, step)
            admin_log.write("permission_change", target=admin)
            admin_log.write("otp_register", target=admin)
        self.stdout.write(f"관리자를 만들었습니다. 회원 번호 {admin.pk}")

    def refuse_existing(self, email):
        if find_admin(email):
            raise CommandError("이미 있는 관리자입니다. OTP를 잃어버렸으면 reset_admin_otp를 쓰세요.")

    def set_password(self, admin):
        password = getpass("비밀번호 (화면에 보이지 않음): ")
        try:
            validate_password(password, admin)
        except ValidationError as error:
            raise CommandError(["비밀번호를 쓸 수 없습니다.", *error.messages]) from None
        if getpass("비밀번호 다시: ") != password:
            raise CommandError("비밀번호가 서로 다릅니다.")
        admin.set_password(password)
