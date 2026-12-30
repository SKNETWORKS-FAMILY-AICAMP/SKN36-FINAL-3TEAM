import logging
from contextlib import contextmanager
from uuid import uuid4

from django.db import Error, connection, transaction
from rest_framework import serializers
from rest_framework.response import Response

from accounts import admin_auth, admin_log
from accounts.deletion import lock_user
from accounts.models import AdminLog
from config.api import ApiError, PageSerializer

from . import catalog

logger = logging.getLogger(__name__)


class ContentSerializer(serializers.Serializer):
    motionId = serializers.RegexField(r"\A[a-z0-9]+(?:-[a-z0-9]+)*\Z", max_length=64)
    name = serializers.CharField(max_length=200)
    apparatus = serializers.ChoiceField(choices=("mat", "reformer"))
    textbookTitle = serializers.CharField(max_length=200, allow_blank=True, default="")
    textbookEdition = serializers.CharField(max_length=100, allow_blank=True, default="")
    sourcePageStart = serializers.IntegerField(min_value=1, max_value=2**53 - 1, allow_null=True, default=None)
    sourcePageEnd = serializers.IntegerField(min_value=1, max_value=2**53 - 1, allow_null=True, default=None)
    sourcePublished = serializers.BooleanField(default=False)
    cueing = serializers.CharField(max_length=5000, allow_blank=True, default="")
    videoUrl = serializers.URLField(max_length=500, allow_blank=True, default="")
    captionsUrl = serializers.URLField(max_length=500, allow_blank=True, default="")
    englishScript = serializers.CharField(max_length=10000, allow_blank=True, default="")
    published = serializers.BooleanField(default=False)
    videoPublished = serializers.BooleanField(default=False)

    def validate_media_url(self, value):
        if value and not value.lower().startswith(("https://", "http://")):
            raise serializers.ValidationError("Use an HTTP or HTTPS URL.")
        return value

    validate_videoUrl = validate_media_url
    validate_captionsUrl = validate_media_url


class ContentChange:
    """콘텐츠 변경 한 번의 활동 기록. 같은 operation_id로 시작과 결과를 남긴다.

    Neo4j와 PostgreSQL을 함께 확정할 수 없어, 바꾸기 전에 시작 기록을 먼저 확정한다.
    시작만 있고 결과가 없으면 바뀌었는지 알 수 없는 작업이다. 시작과 결과는 한 줄씩만 남긴다.
    """

    def __init__(self, view, action, motion_id):
        self.action = action
        self.entry = {
            "admin": view.request.user,
            "request": view.request,
            "target_ref": ("motion", motion_id),
            "operation_id": uuid4(),
        }
        self.result = AdminLog.Result.FAILED  # Neo4j에 확정을 요청하기 전까지는 바뀌지 않는다.

    def write(self, result):
        admin_log.write(self.action, result=result, **self.entry)

    @contextmanager
    def finishing(self):
        """오류로 끝나면 되돌려진 트랜잭션 밖에서 결과를 남긴다. 처음의 오류는 그대로 보낸다."""
        try:
            yield
        except Exception:
            try:
                if not connection.in_atomic_block:
                    connection.close_if_unusable_or_obsolete()  # 끊긴 연결은 새로 만든다.
                self.write_missing_result()
            except Error as error:
                logger.error("Admin log result was not saved (%s)", type(error))
            raise

    def write_missing_result(self):
        """시작 기록은 있고 결과가 없을 때만 남긴다.

        COMMIT은 됐는데 답만 못 받았을 수 있어, 오류만 보고 다시 쓰지 않고 DB를 확인한다.
        그 COMMIT이 아직 처리 중이면 관리자 잠금이 풀릴 때까지 기다린 뒤에 읽는다.
        """
        with transaction.atomic():
            lock_user(self.entry["admin"])
            saved = AdminLog.objects.filter(operation_id=self.entry["operation_id"])
            if list(saved.values_list("result", flat=True)) == [AdminLog.Result.STARTED]:
                self.write(self.result)


def save_content(view, tx, statement, change, motion_id, fields):
    """catalog_transaction()과 lock_request() 안에서 부른다.

    관리자를 잠그기 전에 Neo4j에 먼저 연결한다. 연결을 기다리는 동안 같은 관리자의 다른 요청을 막지 않는다.
    """
    row = tx.run(statement, motion_id=motion_id, fields=fields).single()
    if row is None:
        if statement == catalog.CREATE_CONTENT:
            raise ApiError(409, "CONTENT_ID_EXISTS")
        raise ApiError(404, "NOT_FOUND")
    item = row["item"]
    if item.get("videoPublished") and not item.get("videoUrl"):
        raise serializers.ValidationError({"videoUrl": "A video URL is required to publish video."})
    start, end = item.get("sourcePageStart"), item.get("sourcePageEnd")
    if start is not None and end is not None and end < start:
        raise serializers.ValidationError({"sourcePageEnd": "The last page must be on or after the first page."})
    if item.get("sourcePublished") and not all(
        (item.get("textbookTitle"), item.get("textbookEdition"), start, end)
    ):
        raise serializers.ValidationError({"sourcePublished": "Complete the textbook source before publishing it."})
    change.write(AdminLog.Result.SUCCESS)  # Neo4j를 확정하지 못하면 함께 되돌려진다.
    change.result = AdminLog.Result.UNKNOWN
    try:
        tx.commit()
    except Exception as error:
        # 저장됐는데 답만 못 받았을 수 있어, 저장하지 못한 것과 구분해 알려 준다.
        logger.warning("Content catalog unavailable (%s)", type(error))
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE", details={"save": "unconfirmed"}) from error
    change.result = AdminLog.Result.SUCCESS
    return item


class AdminContentListView(admin_auth.AdminView):
    def get(self, request):
        query = PageSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = catalog.list_content(query.validated_data["page"], query.validated_data["pageSize"])
        admin_auth.save_log(self, "content_list")
        return Response(data)

    def post(self, request):
        serializer = ContentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fields = serializer.validated_data.copy()
        motion_id = fields.pop("motionId")
        change = ContentChange(self, "content_create", motion_id)
        with change.finishing():
            with admin_auth.lock_request(self):  # 시작 기록을 확정하지 못하면 콘텐츠를 바꾸지 않는다.
                change.write(AdminLog.Result.STARTED)
            with catalog.catalog_transaction() as tx, admin_auth.lock_request(self):
                item = save_content(self, tx, catalog.CREATE_CONTENT, change, motion_id, fields)
        return Response(item, status=201)


class AdminContentDetailView(admin_auth.AdminView):
    def patch(self, request, motion_id):
        serializer = ContentSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        fields = serializer.validated_data.copy()
        if fields.pop("motionId", motion_id) != motion_id:
            raise serializers.ValidationError({"motionId": "The motion ID cannot be changed."})
        if not fields:
            raise serializers.ValidationError("Enter at least one field to update.")
        change = ContentChange(self, "content_update", motion_id)
        with change.finishing():
            with admin_auth.lock_request(self):  # 시작 기록을 확정하지 못하면 콘텐츠를 바꾸지 않는다.
                change.write(AdminLog.Result.STARTED)
            with catalog.catalog_transaction() as tx, admin_auth.lock_request(self):
                item = save_content(self, tx, catalog.UPDATE_CONTENT, change, motion_id, fields)
        return Response(item)
