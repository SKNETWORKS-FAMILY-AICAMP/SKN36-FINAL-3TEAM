from django.core.management.base import CommandError
from django.db import transaction

from accounts import admin_log, admin_otp
from accounts.admin_auth import can_log_in
from accounts.admin_setup import AdminCommand
from accounts.deletion import lock_user
from accounts.models import AdminOtp


class Command(AdminCommand):
    help = "관리자의 OTP와 로그인을 모두 끊고 새 OTP를 등록합니다. 잠긴 OTP도 이 방법으로만 풉니다."

    def handle(self, *args, **options):
        admin = self.ask_admin()
        if not can_log_in(admin):
            raise CommandError("사용할 수 없는 계정입니다.")
        otp = AdminOtp.objects.filter(user=admin).first()
        if otp and otp.is_locked:
            self.stdout.write(
                "연속으로 틀려서 잠긴 OTP입니다. 다른 사람이 비밀번호를 알아냈을 수 있으니, "
                "본인이 한 일이 아니면 끝난 뒤 changepassword로 비밀번호도 바꾸세요. "
                f"(아이디 {admin.username})"
            )
        self.confirm("이 관리자를 직접 만나거나 통화해서 본인인지 확인했나요?")
        self.confirm_private()

        # 먼저 끊는다. 아래에서 멈춰도 예전 키와 세션은 다시 쓸 수 없다.
        with transaction.atomic():
            lock_user(admin)
            admin_otp.remove(admin)
            admin_log.write("otp_reset", target=admin)
        self.stdout.write("기존 OTP와 모든 관리자 로그인을 끊었습니다.")

        key, step = self.show_new_key(admin.first_name or f"Admin {admin.pk}")
        with transaction.atomic():
            # 기다리는 동안 권한이 해제됐거나 다른 터미널에서 먼저 등록했을 수 있다.
            if not can_log_in(lock_user(admin)) or AdminOtp.objects.filter(user=admin).exists():
                raise CommandError(
                    "등록하는 사이에 계정이 바뀌어 저장하지 않았습니다. "
                    "인증 앱에서 방금 만든 항목을 지우세요."
                )
            admin_otp.register(admin, key, step)
            admin_log.write("otp_register", target=admin)
        self.stdout.write("새 OTP를 등록했습니다. 인증 앱에서 예전 항목은 지우세요.")
