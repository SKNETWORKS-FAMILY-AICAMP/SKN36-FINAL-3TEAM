from django.db import transaction

from accounts import admin_log, admin_otp
from accounts.admin_setup import AdminCommand
from accounts.deletion import lock_user


class Command(AdminCommand):
    help = "관리자 권한을 해제하고 계정을 쓸 수 없게 합니다. OTP와 로그인도 모두 끊습니다."
    needs_key = False

    def handle(self, *args, **options):
        admin = self.ask_admin()
        self.confirm(f"회원 번호 {admin.pk}의 관리자 권한을 해제할까요?")
        with transaction.atomic():
            admin = lock_user(admin)
            admin.is_staff = admin.is_superuser = admin.is_active = False
            admin.save(update_fields=["is_staff", "is_superuser", "is_active"])
            admin.groups.clear()
            admin.user_permissions.clear()
            admin_otp.remove(admin)
            admin_log.write("permission_change", target=admin)
        self.stdout.write("권한을 해제했습니다.")
