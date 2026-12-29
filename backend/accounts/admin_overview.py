"""Administrator counts backed by the application's PostgreSQL records."""

from datetime import datetime, time

from django.db.models import Count, Q
from django.utils.timezone import now
from rest_framework.response import Response

from inquiries.models import Inquiry
from practice.models import Attempt
from practice.records import SYDNEY

from . import admin_auth
from .models import User


class AdminOverviewView(admin_auth.AdminView):
    def get(self, request):
        checked_at = now()
        day = checked_at.astimezone(SYDNEY).date()
        start = datetime.combine(day, time.min, tzinfo=SYDNEY)
        members = User.objects.filter(
            is_staff=False, member_type__in=User.MemberType.values
        ).aggregate(
            enabled=Count("pk", filter=Q(is_active=True)),
            joinedToday=Count("pk", filter=Q(date_joined__gte=start, date_joined__lte=checked_at)),
        )
        data = {
            "date": day.isoformat(),
            "timeZone": SYDNEY.key,
            "enabledMembers": members["enabled"],
            "membersJoinedToday": members["joinedToday"],
            "practiceSubmissionsToday": Attempt.objects.filter(
                created_at__gte=start, created_at__lte=checked_at
            ).count(),
            "unansweredInquiries": Inquiry.objects.filter(answer="", answered_at__isnull=True).count(),
        }
        admin_auth.save_log(self, "overview_view")
        return Response(data)
