# 데이터베이스 개발 정책

회원과 연습 기록을 저장하는 PostgreSQL 테이블 기준입니다.

✅ 확정 / 🟡 추천, 확인 후 확정 / ⬜ 미정. 표시가 없는 테이블과 칸 이름은 🟡입니다.

| 무엇을 찾나요? | 어디 |
|---|---|
| 다루는 범위, 테이블 목록과 관계 | 1장 |
| 이름, 번호, 시간 규칙 | 2장 |
| 회원, Google 로그인, 관리자 OTP | 3장 |
| 동의 | 4장 |
| 연습 기록, 녹음 위치, 전사문, 평가 결과 | 5장 |
| 점수, 잔디 계산 | 6장 |
| 탈퇴 | 7장 |
| 중복·오류를 막는 제약 | 8장 |
| 만드는 순서, 미정 항목 | 9장, 10장 |

## 1. 범위와 테이블

| 데이터 | 저장소 | 정하는 문서 |
|---|---|---|
| 회원, 관리자 인증 | PostgreSQL | 이 문서 |
| 동의, 탈퇴 | PostgreSQL | 이 문서 |
| 연습, 전사문, 평가 결과, 녹음 위치 | PostgreSQL | 이 문서 |
| 녹음 파일 | S3 (✅) | [backend.md](backend.md) 7장 |
| FAQ, 문의 | PostgreSQL | 별도 DB 설계 문서 (🟡) |
| 챗봇 교재와 벡터 검색 | PostgreSQL + pgvector (✅) | `backend/README.md` |
| 교재, 동작 관계 (챗봇 제외) | Neo4j (✅) | Neo4j 설계 문서 (🟡) |
| 평가 기준 원본과 버전 | Neo4j (🟡) | Neo4j 설계 문서 (🟡) |

```text
accounts_user                       회원, 관리자
├── accounts_consentrecord          동의 기록
│   └── accounts_consentversion     동의 문구와 버전
├── accounts_adminotp               관리자 OTP
├── accounts_adminlog               관리자 활동 기록
├── accounts_deletioncode           탈퇴 본인 확인 코드
├── accounts_deletionrequest        탈퇴 요청
│   └── accounts_deletionitem       삭제 항목별 결과
└── practice_attempt                연습 1번
    ├── practice_recording          녹음 파일 위치 (0~1개)
    ├── practice_transcript         전사문 (0~1개)
    └── practice_evaluationresult   평가 결과 (0~1개)
```

- Google 로그인, 세션 테이블은 도구가 자동으로 만듭니다.
- 수강생 코드, 결제는 만들지 않습니다. (✅)
- 챗봇 교재는 pgvector를 켠 PostgreSQL의 `contents_manual_document`(내용), `contents_search_chunk`(검색용 글과 임베딩), `contents_document_alias`(이름), `contents_exercise_muscle`(근육), `contents_exercise_link`(동작 관계)에 저장합니다. (✅ `backend/contents/models.py`)
- 교재의 판본과 승인 상태는 `contents_manual_revision`에 저장합니다. 회원 공개와 외부 AI 사용은 따로 승인하고, 사용 중인 판본을 둔 채 새 판본을 준비해 확인이 끝나면 전환합니다. 외부 AI 사용을 승인하지 않은 판본은 챗봇 검색 테이블에 넣지 않습니다. 임베딩은 `contents_manual_embedding`에 모델과 버전별로 보관합니다. (✅ `backend/contents/manual_load.py`)

## 2. 공통 규칙

🟡 추천

| 항목 | 규칙 |
|---|---|
| 이름 | DB는 `motion_id`, API는 `motionId` |
| 번호 | Django 자동 번호. `attemptId`만 UUID |
| 시간 | UTC로 저장 |
| 회원 연결 | `settings.AUTH_USER_MODEL` 사용 |
| 동작 ID | 글자로 저장. 저장 전에 Neo4j에 있는 동작인지 확인 |
| 보관 기간 | 코드에 숫자로 쓰지 않고 설정값으로 둠 |

마이그레이션 규칙은 [backend.md](backend.md) 4장을 따릅니다.

## 3. 회원

### `accounts_user`

Django `AbstractUser`에 `member_type`과 `language`만 추가합니다. (✅ `backend/accounts/models.py`)

| 칸 | 내용 |
|---|---|
| `username` | UP 발급 ID. 중복 금지. Google 회원은 서버가 만듦 |
| `password` | 해시. Google 회원은 "비밀번호 사용 불가" |
| `email` | 관리자는 필수. UP 수강생은 비어 있을 수 있음 |
| `first_name` | 화면에 보여 줄 이름 |
| `member_type` | `student` / `general`. 활성 계정은 관리자만 빈칸 가능. 비활성 계정은 빈칸 가능 |
| `language` | `en` 기본 / `ko` / `zh` |
| `is_staff` | 관리자면 참 |
| `is_active` | 계정 사용 가능 여부 |
| `date_joined` | 가입일 |

- 탈퇴가 아니라 관리자 권한만 해제할 때는 계정을 비활성으로 바꾸거나 `member_type`을 함께 정합니다. 그냥 해제하면 저장이 거절됩니다.
- 비활성 계정을 다시 활성으로 바꿀 때도 관리자가 아니면 `member_type`이 있어야 합니다.

### 이메일 중복과 계정 연결

| 경우 | 처리 |
|---|---|
| 회원끼리 이메일이 같음 | 허용 |
| UP 계정과 Google 계정의 이메일이 같음 | 자동으로 합치지 않음. 서로 다른 회원으로 둠 |
| Google 회원 구분 | 이메일이 아니라 Google 고유 번호 (`socialaccount_socialaccount`의 `uid`) |
| 관리자 이메일 | 필수. 대소문자 구분 없이 중복 금지 |

django-allauth 설정:

| 설정 | 값 | 뜻 |
|---|---|---|
| `ACCOUNT_UNIQUE_EMAIL` | `False` | 같은 이메일 가입 허용 (기본값은 막음) |
| `SOCIALACCOUNT_EMAIL_AUTHENTICATION` | `False` (기본값) | 이메일이 같다고 기존 계정으로 로그인시키지 않음 |
| `SOCIALACCOUNT_STORE_TOKENS` | `False` (기본값) | Google 토큰을 저장하지 않음 |

- `ACCOUNT_UNIQUE_EMAIL`은 `False`로 확정했습니다. (✅) 이 값에 따라 DB 제약이 달라지는데 Django가 알려 주지 않으므로, `.env`로 빼지 않고 `settings.py`에 두며 바꾸지 않습니다.
- 이 설정에서는 allauth의 이메일 로그인을 쓸 수 없습니다. 관리자 이메일 로그인은 따로 만듭니다.
- 같은 이메일의 UP 회원이 있을 때 Google 가입과 로그인이 되는지 테스트합니다.

### Google 회원

가입할 때 아래 줄을 한 번에 저장합니다. (🟡)

| 테이블 | 저장하는 것 |
|---|---|
| `accounts_user` | `username`은 `google-`로 시작하는 임의의 값, 이메일, 이름, `member_type`은 `general` |
| `socialaccount_socialaccount` | Google 고유 번호. 나머지 정보(`extra_data`)는 비움 |
| `account_emailaddress` | 이메일. 소유권을 확인한 주소 하나만 저장. 탈퇴 코드는 `verified`가 `True`일 때 이 주소로만 보냄 |
| `accounts_consentrecord` | 약관, 개인정보 동의 |

이름은 가입할 때의 값입니다. (🟡) 이메일은 Google에서 바뀌면 다음 로그인 때 새 주소로 바꾸고, 예전 주소는 지웁니다. 소유권을 확인하지 못한 주소이면 바꾸지 않고, 저장된 주소의 `verified`를 `False`로 바꿔 탈퇴 코드를 막습니다. (✅) 회원 번호, 연습 기록, 동의는 그대로입니다.

### 관리자 OTP (django-otp)

`accounts_adminotp`에 관리자마다 한 줄을 저장합니다. (🟡) django-otp의 기본 테이블(`otp_totp_totpdevice`)은 비밀 키를 암호화하지 않으므로 쓰지 않습니다. 번호 계산과 통과 확인은 django-otp를 씁니다.

| 칸 | 내용 |
|---|---|
| `user` | 관리자. 중복 금지 |
| `secret` | 암호화한 비밀 키. 암호화하지 않은 값은 DB가 거절 |
| `last_step` | 마지막으로 쓴 번호의 순서. 같은 번호를 다시 쓰지 못하게 함 |
| `failures` | 이어서 틀린 횟수. 성공하면 0 |
| `name`, `confirmed` | django-otp의 기본 칸. 쓰지 않음 |

- 인증 앱의 번호를 확인한 뒤에만 줄을 만듭니다. 초기화하면 줄을 지우고 새로 만듭니다.
- 이번 로그인에서 OTP를 통과했는지는 세션으로 확인합니다.
- OTP 비밀 키는 화면, API, 로그에 내보내지 않습니다. 등록할 때 서버 명령을 실행한 터미널에 한 번 보여 주는 것만 예외입니다. (✅)

### `accounts_adminlog`

관리자가 한 일을 남깁니다. 고치거나 지우는 기능은 만들지 않습니다.

| 칸 | 내용 |
|---|---|
| `admin` | 관리자의 내부 번호. 서버 명령으로 한 일은 비움 |
| `action` | `login`, `login_failed`, `otp_failed`, `otp_locked`, `otp_register`, `otp_reset`, `member_view`, `member_search`, `permission_change`, `content_update`, `content_delete`, `deletion_list`, `deletion_view`, `deletion_start`, `deletion_retry` 등 |
| `target_type`, `target_id` | 대상 종류와 번호. 이름, 이메일, 바뀐 내용 전체는 적지 않음 |
| `result` | `success` / `failed` / `started` / `unknown` |
| `operation_id` | 한 작업의 여러 줄을 묶는 UUID. 콘텐츠 등록·수정만 채우고, 나머지는 비움. 조회용 색인 있음. 한 `operation_id`에 `started` 한 줄, 결과(`success`·`failed`·`unknown`) 한 줄까지만 저장되도록 부분 고유 제약 2개를 둠 |
| `ip` | 접속 IP |
| `created_at` | 시각 |

콘텐츠 등록·수정은 시작 줄과 결과 줄을 따로 남깁니다. 저장한 줄을 고칠 수 없어서, 한 줄의 결과를 바꾸는 대신 줄을 더합니다. 이유와 결과 값의 뜻은 [security.md](security.md) 8장에 있습니다.

없는 이메일로 로그인해 관리자를 알 수 없을 때도 `admin`을 비웁니다. 저장한 줄은 DB가 수정과 삭제를 막습니다. (🟡) 보관 기간은 ⬜ 기관 승인이 필요하며, 승인 전에는 지우지 않습니다 ([security.md](security.md) 8장, 9장).

### `accounts_loginattempt`

로그인 실패와 Google 로그인 시작의 횟수를 세는 데만 씁니다. (🟡) 기준은 [security.md](security.md) 1장에 있습니다.

| 칸 | 내용 |
|---|---|
| `id_key`, `ip_key` | 로그인 ID와 접속 IP를 HMAC으로 바꾼 값. 원래 값은 저장하지 않음. Google 로그인 시작은 두 칸에 모두 IP로 만든 값을 넣음 |
| `finished` | 비밀번호 확인이 끝났는지 |
| `counts_for_id` | ID 횟수에 넣는지. 로그인에 성공하면 그 전의 실패는 뺌 |
| `created_at` | 시도한 시각. 1시간이 지난 줄은 로그인 요청이 오거나 정리 명령을 실행할 때 지움 |

## 4. 동의

### `accounts_consentversion`

두 동의 테이블의 코드는 `backend/accounts/models.py`, 저장·철회 함수는 `backend/accounts/consents.py`에 있습니다.

| 칸 | 내용 |
|---|---|
| `kind` | `terms` 이용약관 / `privacy` 개인정보 / `recording_ai` 녹음·외부 AI |
| `version` | 예: `v1`. 같은 종류 안에서 중복 금지 |
| `content_en`, `content_ko`, `content_zh` | 언어별 문구 |
| `change_type` | `wording` 단순 문구 변경 / `material` 업체·목적 등 중요한 변경. 첫 버전은 `material` |
| `effective_at` | 적용 시작 시각 |

이미 쓴 문구는 고치지 않고 새 버전을 추가합니다. 저장한 문구를 고치거나, 빈 문구를 저장하는 것은 DB가 거절합니다.

### `accounts_consentrecord`

| 칸 | 내용 |
|---|---|
| `user` | 회원 |
| `consent_version` | 동의한 문구 버전 |
| `language` | 동의할 때 본 언어 |
| `agreed_at` | 동의 시각 |
| `withdrawn_at` | 철회 시각. 철회 전에는 빈칸 |

- 동의하거나 다시 동의하면 새 줄을 추가합니다.
- 철회하면 그 줄의 `withdrawn_at`만 채웁니다.
- `withdrawn_at`이 채워진 동의는 유효하지 않습니다. 그 밖에는 아래 기준으로 확인합니다. (🟡)

| 언제 | 유효한 동의 |
|---|---|
| 새 제출, 회원이 누르는 "다시 분석" | 지금 적용 중인 버전에 한 동의 |
| 이미 제출한 분석을 계속할 때 | 분석에 연결된 동의. 그 뒤에 나온 새 버전이 모두 `wording`이면 그대로 유효하고, `material`이 하나라도 있으면 유효하지 않음 |

## 5. 연습 기록

상태가 바뀌는 순서는 [backend.md](backend.md) 6장, 응답 형식은 [api.md](api.md)를 봅니다. 코드는 `backend/practice/models.py`에 있습니다.

### `practice_attempt`

녹음을 제출할 때 만듭니다. Discard하거나 다시 녹음한 것은 저장하지 않습니다. (✅)

| 칸 | 내용 |
|---|---|
| `id` | `attemptId`. UUID |
| `user` | 회원 |
| `consent_record` | 처음 제출할 때 유효했던 `recording_ai` 동의 기록. 바꾸지 않음 |
| `processing_consent_record` | 지금 분석에 적용되는 동의 기록. 처음에는 `consent_record`와 같음 |
| `motion_id` | 동작 ID. 동작 이름과 영상 링크는 저장하지 않고 콘텐츠 API로 조회 |
| `level` | `beginner` / `intermediate` / `advanced` |
| `save_original` | Save & get feedback은 참, Feedback only는 거짓 |
| `request_key` | 화면이 보낸 요청 번호. 같은 회원 안에서 중복 금지 |
| `status` | `queued` / `processing` / `completed` / `deferred` / `failed` (✅) |
| `retry_count` | 회원이 "다시 분석"을 누른 횟수. 0부터 시작. 최대 3회 (🟡). 서버의 자동 재시도는 세지 않음 |
| `run_no` | 실행 번호. 1부터 시작, 다시 `queued`가 되면 1 증가 |
| `rubric_version` | 이번 실행에 쓸 평가 기준 버전. `queued`가 될 때 정하고 분석 중에는 바꾸지 않음 |
| `failure_reason` | `ai_error` 재시도 가능 / `consent_outdated` 다시 동의하고 임시 파일이 남아 있으면 재시도 가능 / `consent_withdrawn`, `account_deletion` 재시도 불가 |
| `processing_started_at` | 이번 실행을 시작한 시각. 최대 실행 시간을 넘었는지 확인할 때 사용 |
| `created_at`, `updated_at` | 제출 시각, 마지막 변경 시각 |

- 두 동의 칸에는 본인의 동의만 연결합니다. 외부 AI를 부르기 직전과 재시도 전에 4장의 기준으로 유효한지 확인합니다.
- 회원이 재시도할 때 지금 버전의 동의가 `processing_consent_record`와 다르면 이 칸만 지금 버전의 기록으로 바꿉니다.
- "이어서 하기"는 가장 최근 기록의 `motion_id`와 `level`을 씁니다.
- `user` + `created_at` 인덱스를 만듭니다.

### `practice_recording`

연습 하나에 녹음 파일은 하나만 연결합니다. 재시도할 때도 같은 파일을 씁니다.

| 칸 | 내용 |
|---|---|
| `attempt` | 연습 |
| `kind` | `temp` 임시 / `original` 보관 |
| `s3_key` | S3 파일 위치. 회원 이름과 이메일을 넣지 않음 |
| `cleanup_key` | 이동한 뒤 지워야 할 임시 파일 위치. 지울 것이 없으면 빈칸 |
| `duration_ms` | 서버가 확인한 실제 파일 길이. 120초(120000) 이내 (✅) |
| `expires_at` | 자동 삭제 예정 시각. 비울 수 있음. 한 번 정하면 재시도가 실패해도 늘리지 않음 (✅) |
| `deleted_at` | 실제 삭제 시각 |

| 상황 | 바뀌는 것 |
|---|---|
| 제출 | `temp`로 저장 |
| Save: 분석 완료 (재시도로 완료된 것 포함) | 보관 폴더로 옮기고 `original`로 변경. `expires_at`은 승인된 보관 기간에 맞춤 (✅ 이동) |
| Feedback only: 분석 완료 | 파일을 지우고 `deleted_at` 기록 |
| Save, Feedback only: 보류, 분석 실패 | `temp`로 두고 처음 보류·실패한 때부터 24시간 뒤 삭제 (✅) |
| 동의 철회, 탈퇴로 중단 | Save를 골랐어도 `original`로 옮기지 않음. 삭제 시점은 [security.md](security.md) 4장, 7장을 따름 |

로컬에서는 녹음을 폴더에, 배포한 서버에서는 S3에 저장합니다. (✅) 로컬에는 테스트 녹음만 저장하고 GitHub에 올리지 않습니다.

S3 작업이 실패하면 DB를 성공으로 바꾸지 않습니다.

| 작업 | 순서 |
|---|---|
| 이동 | 보관 폴더에 복사 → 복사 확인 → DB의 `kind`, `s3_key`를 바꾸고 예전 위치를 `cleanup_key`에 저장 → 임시 파일 삭제 → `cleanup_key` 비움 |
| 삭제 | S3에서 삭제 → 성공하면 `deleted_at` 기록 |

| 실패한 곳 | 처리 |
|---|---|
| 복사 | DB는 `temp` 그대로 둠. 같은 위치로 다시 복사 |
| 복사 성공 후 DB 갱신 | DB는 `temp` 그대로 둠. 같은 위치로 다시 복사하고 DB 갱신부터 다시 함 |
| 임시 파일 삭제 | `cleanup_key`를 남겨 두고 다시 삭제 |
| 파일 삭제 | `deleted_at`을 비워 두고 다시 삭제 |

DB에 연결되지 않은 임시 파일은 정기 작업이 지웁니다. 보관 폴더의 연결되지 않은 파일은 로컬에서만 지우고, S3에서는 개수만 알려 줍니다. (🟡) 코드는 `backend/practice/recordings.py`, 명령은 `clear_recordings`입니다. 실제로 지우는 것은 로컬 테스트 DB와 공용 개발 DB에서만 됩니다. 운영에서 자동으로 지우는 것은 승인된 뒤에 켭니다. (⬜)

S3에서는 저장, 재생, 이동, 삭제 전에 버킷이 지금 DB의 것인지 확인합니다([security.md](security.md) 5장). 다르면 모두 멈춥니다. (🟡)

- 보관 위치는 임시 위치에서 폴더 이름만 바꿉니다. Save를 고른 녹음은 `saving/`, Feedback only는 `temp/`에 처음 저장합니다. 예: `saving/abc` → `original/abc`. DB의 `kind`는 둘 다 `temp`입니다. 다시 복사해도 파일이 하나만 남습니다.
- `s3_key`, `cleanup_key` 어디에도 없고 만든 지 24시간이 지난 파일만 지웁니다. 옮기는 중인 복사본을 지우지 않도록 폴더 이름을 빼고 비교합니다. (🟡)
- 탈퇴 삭제 때는 `temp/`, `saving/`, `original/`의 같은 이름을 모두 지웁니다.
- 연습 줄을 지우는 기능을 만들면 마지막에 `bucket_owner.connect()`를 부릅니다. 버킷에 적힌 마지막 연습이 없어지면 과거로 돌아간 DB로 보고 멈추기 때문입니다.

### 분석과 삭제가 동시에 실행될 때

🟡 추천

| 상황 | 규칙 |
|---|---|
| 삭제가 시작된 회원 | 파일 생성, 이동, 결과 저장을 모두 거절 |
| 파일 생성, 이동, 결과 저장 | 직전에 회원 줄 → 연습 줄 순서로 잠그고 탈퇴 상태, `status`, `run_no`를 다시 확인 |
| 삭제 시작 | 같은 순서로 잠그고 요청을 `processing`, 남은 분석을 `failed`로 바꾼 뒤 S3 파일 삭제 |
| 만료된 임시 파일 삭제 | 지우기 직전에 회원 줄을 잠그고 다시 확인. 만료 직전에 누른 "다시 분석"의 파일은 지우지 않음. `queued`, `processing`인 연습의 파일은 끝난 뒤 처리. Save이고 완료됐으면 보관으로 옮기고, 아니면 삭제. 분석 최대 실행 시간을 넘으면 `failed`로 바꾸고 삭제 |
| S3에 복사하는 동안 삭제가 시작됨 | DB 갱신을 거절하고 방금 만든 복사본을 삭제 |

- 정기 작업이 최대 실행 시간을 넘은 `processing` 연습을 찾아 정리합니다. `queued`에서 오래 기다린 연습도 같습니다. 시간은 [backend.md](backend.md) 6장을 따릅니다. (🟡) 강제 종료 방법은 아직 정하지 않았습니다. (⬜)
- S3 작업은 DB를 잠근 채로 하지 않습니다.
- 삭제 항목 `recording`은 진행 중인 S3 업로드·복사가 모두 끝났고 S3에 남은 파일이 없는 것을 확인한 뒤 `success`로 바꿉니다.

녹음 길이는 세 곳에서 확인합니다.

| 위치 | 기준 |
|---|---|
| 화면 | 120초 제한과 자동 종료. 방식은 [frontend.md](frontend.md)에서 정함 |
| 서버 | 업로드된 파일의 실제 길이 확인. 화면이 보낸 값을 믿지 않음 |
| DB | `duration_ms` 120000 이하 |

120초를 넘은 파일은 저장하지 않습니다. (✅) 길이를 재는 방법은 [backend.md](backend.md) 7장을 따릅니다. 안내 방식은 녹음 담당자가 정합니다. (⬜)

연습이 `completed`이고, 녹음이 `original`이며, `deleted_at`이 비어 있고, `expires_at`이 비어 있거나 지나지 않았을 때만 재생할 수 있습니다. 회원이 녹음 동의를 철회한 동안에는 재생할 수 없습니다. (🟡) `original`은 보관 폴더에 복사된 것을 확인한 뒤에만 바꿉니다.

### `practice_transcript`

`completed`와 `deferred`일 때 저장합니다. 연습 하나에 하나만 두고, 다시 분석하면 같은 줄을 바꿉니다.

| 칸 | 내용 |
|---|---|
| `attempt` | 연습 |
| `text` | STT가 만든 글 |
| `confirmed_text`, `confirmed_at` | 회원이 수정한 글과 시각. 전사문 수정을 만들기로 하면 추가 (⬜) |
| `stt_model` | 사용한 STT 모델 이름과 버전 |

전사문 수정은 [backend.md](backend.md) 6장의 결정을 따릅니다. 수정하게 되더라도 STT 원문인 `text`는 바꾸지 않습니다. (🟡)

### `practice_evaluationresult`

`completed`일 때만 저장합니다. 상태 변경과 결과 저장은 한 트랜잭션으로 처리합니다.

| 칸 | 내용 |
|---|---|
| `attempt` | 연습. 하나에 결과 하나 |
| `run_no` | 결과를 만든 실행 번호 |
| `overall_score` | 종합 점수. 0~100. `v0.5-test`부터 서버가 계산 |
| `criteria` | 항목별 점수와 이유. 항목은 `rubric_version`마다 다르고 `v0.5-test`는 5개. api.md와 같은 JSON |
| `correction` | 고친 문장 |
| `rubric_version` | 평가 기준 버전 (✅). 연습 기록의 값과 같아야 저장 |
| `evaluation_model` | 사용한 평가 모델 이름과 버전 |
| `prompt_version` | 사용한 프롬프트 버전 |
| `created_at` | 저장 시각 |

모델과 프롬프트 버전은 서버에만 저장하고 회원 화면에는 보내지 않습니다. 실행마다 이력을 남기는 테이블은 만들지 않습니다.

## 6. 점수와 잔디

테이블을 만들지 않고 조회할 때 계산합니다. 코드는 `backend/practice/records.py`에 있습니다.

| 보여 줄 것 | 계산 |
|---|---|
| 최고 점수 | 전체 기간에서 가장 높은 `overall_score` (✅) |
| 최근 점수 | 가장 최근 기록의 `overall_score` (✅) |
| 최근 5회 평균 | 최근 `completed` 기록 5개의 평균. 5개보다 적으면 있는 기록만으로 평균 (✅). 반올림한 정수 (🟡) |
| 잔디 | 최근 12주 (✅). 날짜별 제출 횟수, `created_at` 기준 (🟡). 임시로 오늘까지 84일을 보냄. 시작일과 주 경계는 ⬜ |
| 연습 기록 | 전체 기록, 최신순 (✅) |
| 연속 연습 일수 | 1회 이상 제출한 날이 이어진 수. 오늘 제출이 없으면 어제까지 이어진 수. 어제도 없으면 0 (🟡) |
| 최근 30일 평균, 실력 변화 그래프 | LATER |

- 점수는 `completed` 기록만 씁니다. (✅)
- 제출 횟수는 `practice_attempt`의 줄 수입니다. 상태와 상관없이 세고, 재시도는 줄이 늘지 않아 다시 세지 않습니다. (🟡)
- 연습 기록 목록에는 모든 상태를 보여 줍니다. (🟡)
- 점수가 없으면 API는 `null`을 보내고 화면은 `—`로 표시합니다. (✅ 표시, 🟡 `null`)
- DB에는 UTC로 저장하고, 화면 표시와 날짜별 집계는 `Australia/Sydney`로 바꿔서 합니다. (✅)
- 시차를 숫자(`+10`)로 쓰지 않고 시간대 이름을 써서 서머타임을 반영합니다. (✅)

## 7. 탈퇴

### `accounts_deletionrequest`

| 칸 | 내용 |
|---|---|
| `user` | 회원. 취소하지 않은 요청은 하나만 |
| `status` | `received` 접수 / `processing` 처리 중 / `partial_failed` 일부 실패 / `completed` 내부 삭제 완료 / `cancelled` 취소 |
| `requested_at` | 요청 시각 |
| `scheduled_at` | 삭제를 시작할 수 있는 가장 빠른 시각. 요청 7일 뒤 (✅). 실제 시작 시각은 `started_at` |
| `cancelled_at` | 취소 시각. 취소하지 않으면 빈칸 |
| `started_at`, `completed_at` | 시작, 완료 시각 |
| `handled_by` | 처리한 관리자 |

### `accounts_deletioncode`

Google 회원의 본인 확인 코드입니다. 보낼 때마다 한 줄을 만들고, 가장 최근 줄만 쓸 수 있습니다. (🟡) 코드와 이메일 주소는 저장하지 않습니다.

| 칸 | 내용 |
|---|---|
| `user` | 회원 |
| `code_hash` | 회원, 로그인 세션, 코드를 합친 해시. 보내지 못했거나 이메일이 바뀌어 무효가 되면 빈칸 |
| `failures` | 틀린 횟수 |
| `created_at`, `expires_at` | 만든 시각, 끝나는 시각 |
| `used_at` | 사용한 시각 |

발송과 실패 횟수도 이 줄로 셉니다. 끝난 지 하루가 지난 줄은 그 회원이 코드를 다시 받을 때 지웁니다.

### `accounts_deletionitem`

| 칸 | 내용 |
|---|---|
| `request` | 탈퇴 요청 |
| `item` | 아래 항목. 요청 하나에 한 번만 |
| `status` | `pending` / `success` / `failed` |
| `try_count` | 시도 횟수 |
| `error` | 실패 이유. 개인정보는 적지 않음 |
| `processed_at` | 처리 시각 |

아래 순서대로 지웁니다.

| 순서 | `item` | 지울 것 |
|---|---|---|
| 1 | `recording` | 녹음 원본, 임시 녹음 (`s3_key`, `cleanup_key`, 연결되지 않은 복사본 모두) |
| 2 | `practice` | 전사문, 평가 결과, 연습 기록 |
| 3 | `chat` | 챗봇 대화. 저장하지 않는 동안에는 이 항목을 만들지 않음 (🟡) |
| 4 | `inquiry` | 문의 |
| 5 | `profile` | 이메일, 이름, Google 연결 정보, 본인 확인 코드, 세션, OTP |

- `recording`이 `success`가 되기 전에는 `practice`를 지우지 않고 `pending`으로 둡니다. 파일 위치가 연습 기록에 있기 때문입니다.
- 연습 기록은 S3 파일 삭제 확인 → `practice_recording` 줄 삭제 → `practice_attempt` 줄 삭제 순서로 지웁니다. 녹음 줄이 남아 있으면 연습 줄을 지울 수 없습니다(`PROTECT`). 전사문과 평가 결과는 연습 줄과 함께 지워집니다(`CASCADE`).
- 모든 항목이 `success`일 때만 요청을 `completed`로 바꿉니다. (✅)

### 탈퇴 후 남는 데이터

회원 줄은 남기고 개인정보만 지우는 방식으로 만듭니다. (🟡) 실제로 남겨도 되는지와 기간은 ⬜ 기관 승인 전까지 미정입니다.

| 데이터 | 처리 | 상태 |
|---|---|---|
| `email`, `first_name`, `last_name` | 빈칸 | 🟡 |
| `username` | 원래 ID를 알 수 없는 임의의 값 | 🟡 |
| `password` | "비밀번호 사용 불가" | 🟡 |
| `is_active`, `is_staff`, `is_superuser` | 모두 거짓. 권한 그룹도 해제 | 🟡 |
| Google 연결 정보 | `socialaccount_socialaccount`, `account_emailaddress`에서 삭제 | 🟡 |
| OTP 등록 정보 | 삭제 | 🟡 |
| 로그인 세션 | 탈퇴를 접수할 때와 삭제 처리를 시작할 때 모두 종료 | 🟡 |
| 회원 줄 | 남김 | ⬜ 승인, 기간 |
| 동의 이력 | 승인 전에는 삭제 기능을 만들지 않음 | ⬜ 보관 여부, 기간 |
| 탈퇴 처리 이력 | 요청, 항목별 결과, 시각을 남김 | ✅ 기록, ⬜ 기간 |
| 외부 AI 업체, 백업에 남은 데이터 | 내부 삭제 완료와 구분해서 표시 | ⬜ 처리 방법 |

- 회원 줄과 이력이 남으면 완전히 익명이 된 것이 아닙니다. 접근할 수 있는 사람을 관리자로 제한합니다.
- 다시 가입하면 새 회원으로 만듭니다. (🟡)

## 8. DB 제약

| 막을 것 | 제약 |
|---|---|
| 두 번 제출 | `user` + `request_key` 중복 금지 |
| 결과 두 번 저장 | 평가 결과의 `attempt` 중복 금지 |
| 녹음 여러 개 | 녹음의 `attempt` 중복 금지 |
| 전사문 여러 개 | 전사문의 `attempt` 중복 금지 |
| 잘못된 상태 | 연습의 `status`는 정해진 5개만 |
| 잘못된 점수 | `overall_score`는 0~100 |
| 너무 긴 녹음 | `duration_ms`는 1~120000 |
| 너무 많은 재시도 | DB는 `retry_count`가 0 이상인지만 확인. 최대 횟수는 바뀔 수 있어 서버 코드에서 확인 (🟡) |
| 잘못된 실행 번호 | 연습의 `run_no`는 1 이상 |
| 잘못된 난이도 | `beginner`, `intermediate`, `advanced`만 |
| 잘못된 회원 유형 | `student`, `general`, 빈칸만 |
| 회원 유형 없는 일반 회원 | 활성 계정은 관리자가 아니면 `member_type` 필수. 비활성 계정은 예외 (✅ `user_member_type_required`) |
| 잘못된 동의 변경 종류 | `wording`, `material`만 |
| 잘못된 언어 | `en`, `ko`, `zh`만 |
| 같은 문구 버전 두 번 | `kind` + `version` 중복 금지 |
| 같은 동의 두 번 | `withdrawn_at`이 빈 줄은 `user` + `consent_version` 중복 금지 |
| 탈퇴 요청 두 번 | `cancelled`가 아닌 요청은 `user` 중복 금지 |
| 7일이 지나기 전 삭제 시작 | `scheduled_at`은 `requested_at`의 7일 뒤부터, `started_at`은 `scheduled_at`부터 가능 |
| 탈퇴 상태와 시각이 다름 | `cancelled_at`, `started_at`, `completed_at`은 그 상태일 때만 채움 |
| 탈퇴 시각의 순서가 뒤바뀜 | `cancelled_at`은 `requested_at`부터, `completed_at`은 `started_at`부터 가능 |
| 삭제 항목 두 번 | `request` + `item` 중복 금지 |
| 관리자 OTP 두 개, 암호화하지 않은 OTP 키 | `user` 중복 금지, `secret`은 암호문만 |
| 활동 기록 수정, 삭제 | 거절 |
| 관리자 이메일 없음 | `is_staff`가 참이면 `email` 필수 |
| 관리자 이메일 중복 | `is_staff`가 참이면 이메일 중복 금지 (대소문자 구분 없음) |
| 회원 줄 삭제 | 연결된 기록이 있으면 거절 (`PROTECT`) |
| 녹음 줄이 남은 연습 줄 삭제 | 거절 (`PROTECT`) |

## 9. 만드는 순서

1. `accounts_user`. 다른 모든 마이그레이션보다 먼저 만듭니다. (✅) allauth 설정도 이때 넣습니다. 시작하기 전에 이미 실행한 마이그레이션이 있는지 [backend.md](backend.md) 4장의 방법으로 확인합니다.
2. 동의 2개
3. 연습 기록 4개. 연습 → 녹음 → 평가 결과 → 전사문
4. OTP, 관리자 활동 기록
5. 탈퇴 2개

## 10. 미정

| 항목 | 어디 |
|---|---|
| 콘텐츠·큐잉 연동 전에 확정할 것 (실제 동작 목록과 번호) | [backend.md](backend.md) 4장, 10장 |
| 전사문 수정, 분석 실행 도구와 강제 종료 방법, 파일럿 제안인 횟수와 시간의 확정 | [backend.md](backend.md) 6장 |
| 원본 보관 기간, 동의 철회, 탈퇴 후 보관 등 기관 승인 항목 | [security.md](security.md) 9장 |

마케팅 동의와 챗봇 대화 저장 테이블은 이번에 만들지 않습니다. (🟡)

보관 기간이 승인되기 전에는 테스트 데이터만 씁니다. (✅)
