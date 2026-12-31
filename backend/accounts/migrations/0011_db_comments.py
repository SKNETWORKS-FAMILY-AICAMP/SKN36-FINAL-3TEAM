from django.db import migrations

# DB의 모든 테이블과 컬럼에 한글 설명을 붙인다. DBeaver의 Comment 칸에서 볼 수 있다.
# 모델의 db_comment를 쓰지 않은 이유, 설명을 추가하고 고치는 방법은 docs/handover/database.md에 있다.
# {테이블: (테이블 설명, {컬럼: 설명})}. 병합된 뒤에는 고치지 않고 새 마이그레이션에서 바꾼다.
COMMENTS = {
    # ----- 회원, 동의, 로그인, 탈퇴, 관리자 (accounts) -----
    "accounts_user": (
        "회원과 관리자 계정",
        {
            "id": "회원 내부 번호. 다른 테이블이 회원을 가리킬 때 사용",
            "password": "비밀번호 해시. Google 회원은 비밀번호로 로그인할 수 없는 값",
            "last_login": "마지막 로그인 시각",
            "is_superuser": "Django 전체 권한 여부. 관리자 구분은 is_staff를 사용",
            "username": "로그인 ID. 수강생은 UP 발급 ID, Google 회원은 서버가 만든 google- 값",
            "first_name": "화면에 보여 줄 이름. 성과 이름을 나누지 않음",
            "last_name": "Django 기본 성 컬럼. 사용하지 않음",
            "email": "이메일. 관리자는 필수이며 중복 금지, 회원은 비어 있거나 겹칠 수 있음",
            "is_staff": "관리자 여부",
            "is_active": "계정 사용 가능 여부. 거짓이면 로그인할 수 없음",
            "date_joined": "계정을 만든 시각(가입일)",
            "member_type": "회원 유형. student=UP 수강생, general=일반(Google) 회원. 관리자와 비활성 계정은 빈칸 가능",
            "language": "화면 언어. en=영어, ko=한국어, zh=중국어",
        },
    ),
    "accounts_user_groups": (
        "회원과 권한 그룹의 연결. Django 기본 테이블이며 현재 권한 확인에 사용하지 않음",
        {
            "id": "연결 번호",
            "user_id": "회원 번호 (accounts_user.id)",
            "group_id": "권한 그룹 번호 (auth_group.id)",
        },
    ),
    "accounts_user_user_permissions": (
        "회원에게 직접 준 권한. Django 기본 테이블이며 현재 권한 확인에 사용하지 않음",
        {
            "id": "연결 번호",
            "user_id": "회원 번호 (accounts_user.id)",
            "permission_id": "권한 번호 (auth_permission.id)",
        },
    ),
    "accounts_consentversion": (
        "동의 문구의 버전. 저장한 문구는 고칠 수 없고 새 버전을 추가함",
        {
            "id": "동의 문구 번호",
            "kind": "동의 종류. terms=이용약관, privacy=개인정보, recording_ai=녹음과 외부 AI",
            "version": "버전 이름(예: v1). 같은 종류 안에서 중복 금지",
            "content_en": "영어 문구 전문",
            "content_ko": "한국어 문구 전문",
            "content_zh": "중국어 문구 전문",
            "change_type": "변경 종류. wording=단순 문구 변경, material=중요한 변경(첫 버전 포함)",
            "effective_at": "이 버전을 적용하기 시작하는 시각",
        },
    ),
    "accounts_consentrecord": (
        "회원의 동의 기록. 동의할 때마다 한 줄 추가하고 철회해도 지우지 않음",
        {
            "id": "동의 기록 번호",
            "language": "동의할 때 본 문구의 언어(en, ko, zh)",
            "agreed_at": "동의한 시각",
            "withdrawn_at": "동의를 철회한 시각. 철회하지 않았으면 비어 있음",
            "user_id": "동의한 회원 번호 (accounts_user.id)",
            "consent_version_id": "동의한 문구 번호 (accounts_consentversion.id)",
        },
    ),
    "accounts_loginattempt": (
        "로그인 시도 횟수 제한용 기록. 1시간이 지나면 정리 대상",
        {
            "id": "시도 번호",
            "id_key": "입력한 로그인 ID를 되돌릴 수 없게 바꾼 값(HMAC). Google 로그인은 IP로 만든 값",
            "ip_key": "접속 IP를 되돌릴 수 없게 바꾼 값(HMAC)",
            "finished": "비밀번호 등의 확인이 끝났는지 여부",
            "counts_for_id": "ID별 실패 횟수에 포함하는지 여부. 로그인에 성공하면 이전 실패는 제외",
            "created_at": "시도한 시각",
        },
    ),
    "accounts_deletionrequest": (
        "회원 탈퇴 요청. 취소한 요청도 남기고, 다시 요청하면 새 줄을 추가함",
        {
            "id": "탈퇴 요청 번호",
            "status": "처리 상태. received=접수, processing=처리 중, partial_failed=일부 실패, "
            "completed=내부 삭제 완료, cancelled=취소",
            "requested_at": "회원이 탈퇴를 요청한 시각",
            "scheduled_at": "삭제를 시작할 수 있는 가장 빠른 시각(요청 7일 뒤부터). 실제 시작은 started_at",
            "cancelled_at": "요청을 취소한 시각. 취소하지 않았으면 비어 있음",
            "started_at": "삭제를 실제로 시작한 시각",
            "completed_at": "내부 데이터 삭제를 마친 시각",
            "handled_by_id": "삭제를 처리한 관리자 번호 (accounts_user.id)",
            "user_id": "탈퇴를 요청한 회원 번호 (accounts_user.id)",
        },
    ),
    "accounts_deletioncode": (
        "Google 회원의 탈퇴 본인 확인 코드. 이메일을 보낼 때마다 한 줄이며 가장 최근 것만 유효",
        {
            "id": "코드 번호",
            "code_hash": "회원, 로그인 세션, 코드를 합쳐 만든 해시. 발송 실패나 무효 처리 시 빈칸",
            "failures": "이 코드를 틀리게 입력한 횟수",
            "created_at": "코드를 만든 시각",
            "expires_at": "코드의 유효 시간이 끝나는 시각",
            "used_at": "코드로 본인 확인을 마친 시각. 사용하지 않았으면 비어 있음",
            "user_id": "코드를 받는 회원 번호 (accounts_user.id)",
        },
    ),
    "accounts_adminotp": (
        "관리자 OTP 등록 정보. 관리자마다 한 줄이며 초기화하면 지우고 새로 만듦",
        {
            "id": "OTP 등록 번호",
            "name": "OTP 기기 이름. django-otp 기본 컬럼이며 사용하지 않음",
            "confirmed": "기기 확인 여부. django-otp 기본 컬럼이며 사용하지 않음",
            "secret": "OTP 번호를 계산하는 비밀 키의 암호문. 원래 값은 저장하지 않음",
            "last_step": "마지막으로 사용한 OTP 번호의 순서. 같은 번호의 재사용을 막음",
            "failures": "OTP를 연속으로 틀린 횟수. 성공하면 0, 20회면 잠금",
            "user_id": "OTP를 등록한 관리자 번호 (accounts_user.id)",
        },
    ),
    "accounts_adminlog": (
        "관리자 활동 기록. 추가만 가능하며 수정과 삭제는 DB가 막음",
        {
            "id": "활동 기록 번호",
            "action": "한 일의 종류(예: login, member_view, content_update)",
            "target_type": "대상의 종류(예: user, motion). 대상이 없으면 빈칸",
            "target_id": "대상의 번호나 ID. 이름과 이메일은 적지 않음",
            "result": "결과. started=시작, success=성공, failed=실패, unknown=성공 여부를 알 수 없음",
            "ip": "관리자의 접속 IP. 서버 명령으로 한 일은 비어 있음",
            "created_at": "기록한 시각",
            "admin_id": "활동한 관리자 번호 (accounts_user.id). 서버 명령이나 알 수 없는 계정은 비어 있음",
            "operation_id": "한 작업의 시작 줄과 결과 줄을 묶는 번호. 한 줄로 끝나는 기록은 비어 있음",
        },
    ),
    # ----- 연습, 녹음, 평가 (practice) -----
    "practice_attempt": (
        "큐잉 연습 기록. 녹음을 제출할 때마다 한 줄이며 다시 분석해도 늘지 않음",
        {
            "id": "연습 번호(UUID). API의 attemptId",
            "motion_id": "연습한 동작 ID. 동작 정보는 Neo4j에 있어 외래 키가 없음",
            "level": "연습 난이도. beginner=초급, intermediate=중급, advanced=고급",
            "save_original": "녹음 보관 선택. 참=저장하고 피드백 받기, 거짓=피드백만 받기",
            "request_key": "화면이 제출마다 만든 요청 번호. 같은 제출이 두 번 저장되는 것을 막음",
            "status": "분석 상태. queued=대기, processing=분석 중, completed=완료, deferred=판정 보류, failed=실패",
            "retry_count": "회원이 다시 분석을 누른 횟수. 0부터 시작하며 서버의 자동 재시도는 세지 않음",
            "run_no": "현재 분석의 실행 번호. 1부터 시작하고 다시 분석할 때마다 1 증가",
            "rubric_version": "이번 분석에 적용할 평가 기준 버전",
            "failure_reason": "분석 실패 이유. ai_error=AI 오류, consent_outdated=동의 문구 변경, "
            "consent_withdrawn=동의 철회, account_deletion=탈퇴 처리. 실패가 아니면 빈칸",
            "processing_started_at": "이번 분석을 시작한 시각. 제출 시각은 created_at",
            "created_at": "연습을 제출한 시각",
            "updated_at": "연습 기록을 마지막으로 변경한 시각",
            "consent_record_id": "처음 제출할 때의 녹음 동의 번호 (accounts_consentrecord.id). 바꾸지 않음",
            "processing_consent_record_id": "현재 분석에 적용하는 녹음 동의 번호 (accounts_consentrecord.id). "
            "다시 분석할 때 바뀔 수 있음",
            "user_id": "연습한 회원 번호 (accounts_user.id)",
        },
    ),
    "practice_recording": (
        "연습 녹음 파일의 위치와 보관 상태. 파일 자체는 별도 저장소에 있음",
        {
            "id": "녹음 번호",
            "kind": "보관 상태. temp=임시, original=보관 폴더로 옮긴 녹음",
            "s3_key": "현재 녹음 파일의 저장 위치",
            "cleanup_key": "보관 폴더로 옮긴 뒤 지워야 할 예전 임시 파일의 위치. 없으면 빈칸",
            "duration_ms": "녹음 길이(밀리초). 최대 120000",
            "expires_at": "녹음 파일의 삭제 예정 시각. 정해지지 않았으면 비어 있음",
            "deleted_at": "녹음 파일을 실제로 삭제한 시각. 삭제 전이면 비어 있음",
            "attempt_id": "녹음이 속한 연습 번호 (practice_attempt.id). 연습마다 하나",
        },
    ),
    "practice_evaluationresult": (
        "완료된 연습의 평가 결과. 연습마다 하나",
        {
            "id": "평가 결과 번호",
            "run_no": "이 결과를 만든 분석의 실행 번호 (practice_attempt.run_no)",
            "overall_score": "종합 점수(0~100)",
            "criteria": "평가 항목별 점수와 이유(JSON 목록. key, score, reason)",
            "correction": "교정한 큐잉 문장",
            "rubric_version": "이 결과에 적용한 평가 기준 버전",
            "evaluation_model": "평가에 사용한 AI 모델. 회원에게 보여 주지 않음",
            "prompt_version": "평가에 사용한 프롬프트 버전. 회원에게 보여 주지 않음",
            "created_at": "평가 결과를 저장한 시각",
            "attempt_id": "평가한 연습 번호 (practice_attempt.id)",
        },
    ),
    # ----- FAQ, 문의 (contents, inquiries) -----
    "contents_faq": (
        "자주 묻는 질문. 영어는 필수, 한국어와 중국어는 선택",
        {
            "id": "FAQ 번호",
            "question_en": "영어 질문",
            "answer_en": "영어 답변",
            "question_ko": "한국어 질문. 번역이 없으면 빈칸",
            "answer_ko": "한국어 답변. 번역이 없으면 빈칸",
            "question_zh": "중국어 질문. 번역이 없으면 빈칸",
            "answer_zh": "중국어 답변. 번역이 없으면 빈칸",
            "sort_order": "화면 표시 순서. 작은 값이 먼저 나옴",
            "created_at": "FAQ를 등록한 시각",
            "updated_at": "FAQ를 마지막으로 수정한 시각",
        },
    ),
    "contents_inquiry": (
        "회원의 1:1 문의와 관리자 답변",
        {
            "id": "문의 번호",
            "body": "회원이 작성한 문의 내용",
            "created_at": "문의를 등록한 시각",
            "answer": "관리자의 답변 내용. 답변 전이면 빈칸",
            "answered_at": "관리자가 답변한 시각. 답변 전이면 비어 있음",
            "answered_by_id": "답변한 관리자 번호 (accounts_user.id)",
            "user_id": "문의한 회원 번호 (accounts_user.id)",
        },
    ),
    # ----- 로그인 세션 (Django, allauth) -----
    "django_session": (
        "로그인 상태를 저장하는 서버 세션. 회원과 관리자 모두 사용",
        {
            "session_key": "세션 번호. 브라우저 쿠키의 값과 같음",
            "session_data": "세션에 저장한 내용. 로그인한 계정과 Google 가입 대기 정보 등",
            "expire_date": "세션이 만료되는 시각",
        },
    ),
    "usersessions_usersession": (
        "계정별 로그인 기기 목록. 모든 기기 로그아웃에 사용하며 로그인 내용은 django_session에 있음",
        {
            "id": "목록 번호",
            "created_at": "목록에 등록한 시각(로그인 시각)",
            "ip": "로그인할 때의 접속 IP",
            "last_seen_at": "마지막 접속 시각용 컬럼. 현재는 로그인할 때만 기록",
            "session_key": "연결된 세션 번호 (django_session.session_key)",
            "user_agent": "로그인한 브라우저와 기기 정보",
            "data": "allauth의 추가 정보(JSON). 현재 사용하지 않음",
            "user_id": "로그인한 회원 또는 관리자 번호 (accounts_user.id)",
        },
    ),
    # ----- Google 로그인과 이메일 (allauth) -----
    "socialaccount_socialaccount": (
        "회원과 Google 계정의 연결",
        {
            "id": "연결 번호",
            "provider": "로그인 서비스 이름. 현재는 google",
            "uid": "Google이 정한 계정 고유 번호. 이메일 대신 이 값으로 회원을 찾음",
            "last_login": "이 Google 계정을 마지막으로 확인한 시각",
            "date_joined": "Google 계정을 연결한 시각",
            "extra_data": "Google이 보낸 추가 정보(JSON). 저장하지 않고 비워 둠",
            "user_id": "연결된 회원 번호 (accounts_user.id)",
        },
    ),
    "socialaccount_socialapp": (
        "외부 로그인 서비스 설정. 환경변수로 설정하므로 현재 사용하지 않음",
        {
            "id": "설정 번호",
            "provider": "로그인 서비스 종류(예: google)",
            "name": "설정을 구분하는 이름",
            "client_id": "서비스가 발급한 클라이언트 ID",
            "secret": "서비스가 발급한 클라이언트 비밀 값",
            "key": "일부 서비스에서만 쓰는 추가 키",
            "provider_id": "같은 종류의 서비스를 여러 개 연결할 때 구분하는 ID",
            "settings": "서비스별 추가 설정(JSON)",
        },
    ),
    "socialaccount_socialtoken": (
        "외부 로그인 토큰. 토큰을 저장하지 않도록 설정해 현재 사용하지 않음",
        {
            "id": "토큰 번호",
            "token": "접근 토큰",
            "token_secret": "갱신 토큰 또는 토큰 비밀 값",
            "expires_at": "접근 토큰이 만료되는 시각",
            "account_id": "외부 계정 연결 번호 (socialaccount_socialaccount.id)",
            "app_id": "외부 로그인 설정 번호 (socialaccount_socialapp.id)",
        },
    ),
    "account_emailaddress": (
        "Google 회원의 이메일과 인증 여부. 탈퇴 확인 코드를 보낼 때 사용",
        {
            "id": "이메일 번호",
            "email": "이메일 주소",
            "verified": "주소의 주인을 확인했는지 여부. 참일 때만 탈퇴 코드를 보냄",
            "primary": "대표 이메일 여부",
            "user_id": "이메일의 회원 번호 (accounts_user.id)",
        },
    ),
    "account_emailconfirmation": (
        "이메일 인증 메일의 발송 기록. allauth 기본 테이블이며 현재 사용하지 않음",
        {
            "id": "발송 기록 번호",
            "created": "인증 정보를 만든 시각",
            "sent": "인증 메일을 보낸 시각",
            "key": "인증 링크에 넣는 확인 값",
            "email_address_id": "인증할 이메일 번호 (account_emailaddress.id)",
        },
    ),
    # ----- 권한과 관리 (Django 기본) -----
    "auth_group": (
        "권한 그룹. Django 기본 테이블이며 현재 권한 확인에 사용하지 않음",
        {"id": "권한 그룹 번호", "name": "권한 그룹 이름"},
    ),
    "auth_group_permissions": (
        "권한 그룹과 권한의 연결. Django 기본 테이블이며 현재 권한 확인에 사용하지 않음",
        {
            "id": "연결 번호",
            "group_id": "권한 그룹 번호 (auth_group.id)",
            "permission_id": "권한 번호 (auth_permission.id)",
        },
    ),
    "auth_permission": (
        "Django가 모델마다 자동으로 만든 권한 목록. 현재 권한 확인에 사용하지 않음",
        {
            "id": "권한 번호",
            "name": "사람이 읽는 권한 이름",
            "content_type_id": "권한이 적용되는 모델 번호 (django_content_type.id)",
            "codename": "코드에서 쓰는 권한 이름(예: add_user)",
        },
    ),
    "django_content_type": (
        "Django에 등록된 모델 목록. 권한이 어느 모델의 것인지 구분할 때 사용",
        {"id": "모델 번호", "app_label": "모델이 속한 앱 이름", "model": "모델 이름(소문자)"},
    ),
    "django_admin_log": (
        "Django 기본 관리자 페이지의 작업 기록. 그 페이지를 열지 않아 사용하지 않음. 실제 활동은 accounts_adminlog",
        {
            "id": "작업 기록 번호",
            "action_time": "작업한 시각",
            "object_id": "작업한 대상의 번호",
            "object_repr": "작업한 대상의 표시 이름",
            "action_flag": "작업 종류. 1=추가, 2=수정, 3=삭제",
            "change_message": "변경한 내용",
            "content_type_id": "대상의 모델 번호 (django_content_type.id)",
            "user_id": "작업한 관리자 번호 (accounts_user.id)",
        },
    ),
    "django_migrations": (
        "이 DB에 적용한 마이그레이션 목록. 직접 수정하지 않음",
        {
            "id": "적용 기록 번호",
            "app": "마이그레이션이 속한 앱 이름",
            "name": "마이그레이션 파일 이름",
            "applied": "적용한 시각",
        },
    ),
}


# 설명마다 한 번씩 실행한다. 이미 다른 설명이 있는 곳은 건드리지 않아서, 적용하거나 되돌려도 그 설명이 남는다.
APPLY = """
    IF found IS NULL THEN
        EXECUTE format('COMMENT ON %s IS %L', target, item.comment);
    END IF;
"""

UNDO = """
    IF found = item.comment THEN
        EXECUTE format('COMMENT ON %s IS NULL', target);
    END IF;
"""


def quoted(text):
    return "'" + text.replace("'", "''") + "'"


def make_sql(action):
    rows = []
    for table, (about, columns) in COMMENTS.items():
        rows.append(f"({quoted(table)}, NULL, {quoted(about)})")
        rows += [f"({quoted(table)}, {quoted(column)}, {quoted(text)})" for column, text in columns.items()]
    return f"""
DO $do$
DECLARE
    item record;
    target text;
    found text;
BEGIN
FOR item IN SELECT * FROM (VALUES
{",\n".join(rows)}
) AS list (table_name, column_name, comment) LOOP
    IF item.column_name IS NULL THEN
        target := format('TABLE public.%I', item.table_name);
        found := obj_description(format('public.%I', item.table_name)::regclass, 'pg_class');
    ELSE
        target := format('COLUMN public.%I.%I', item.table_name, item.column_name);
        found := (
            SELECT col_description(attrelid, attnum) FROM pg_attribute
            WHERE attrelid = format('public.%I', item.table_name)::regclass AND attname = item.column_name
        );
    END IF;
{action}
END LOOP;
END
$do$;
"""


class Migration(migrations.Migration):

    # 설명을 붙일 테이블을 만드는 마이그레이션이 모두 먼저 실행되어야 한다.
    dependencies = [
        ("accounts", "0010_admin_log_operation"),
        ("practice", "0002_recording_duration_120s"),
        ("contents", "0001_initial"),
        ("inquiries", "0001_initial"),
        ("account", "0009_emailaddress_unique_primary_email"),
        ("socialaccount", "0006_alter_socialaccount_extra_data"),
        ("usersessions", "0001_initial"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("sessions", "0001_initial"),
    ]

    operations = [migrations.RunSQL(make_sql(APPLY), make_sql(UNDO))]
