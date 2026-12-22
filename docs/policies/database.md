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
| FAQ, 문의 | PostgreSQL | 별도 DB 설계 문서 (⬜) |
| 교재, 동작 관계, 벡터 검색 | Neo4j (✅) | Neo4j 설계 문서 (⬜) |
| 평가 기준 원본과 버전 | ⬜ | 저장소를 정한 뒤 해당 설계 문서 |

```text
accounts_user                       회원, 관리자
├── accounts_consentrecord          동의 기록
│   └── accounts_consentversion     동의 문구와 버전
├── accounts_deletionrequest        탈퇴 요청
│   └── accounts_deletionitem       삭제 항목별 결과
└── practice_attempt                연습 1번
    ├── practice_recording          녹음 파일 위치 (0~1개)
    ├── practice_transcript         전사문 (0~1개)
    └── practice_evaluationresult   평가 결과 (0~1개)
```

- Google 로그인, OTP, 세션 테이블은 도구가 자동으로 만듭니다.
- 수강생 코드, 결제, pgvector는 만들지 않습니다. (✅)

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

Django `AbstractUser`에 `member_type`과 `language`만 추가합니다.

| 칸 | 내용 |
|---|---|
| `username` | UP 발급 ID. 중복 금지. Google 회원은 서버가 만듦 |
| `password` | 해시. Google 회원은 "비밀번호 사용 불가" |
| `email` | 관리자는 필수. UP 수강생은 비어 있을 수 있음 |
| `first_name` | 화면에 보여 줄 이름 |
| `member_type` | `student` / `general`. 관리자는 빈칸 |
| `language` | `en` 기본 / `ko` / `zh` |
| `is_staff` | 관리자면 참 |
| `is_active` | 계정 사용 가능 여부 |
| `date_joined` | 가입일 |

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

- `ACCOUNT_UNIQUE_EMAIL`은 **첫 마이그레이션 전에** 확정합니다. 이 설정에 따라 이메일 고유성 제약이 달라질 수 있으므로, 마이그레이션 이후에는 임의로 바꾸지 않습니다.
- 적용하기 전에 설치된 allauth 버전과 이미 실행한 마이그레이션이 있는지 확인합니다.
- 이 설정에서는 allauth의 이메일 로그인을 쓸 수 없습니다. 관리자 이메일 로그인은 따로 만듭니다.
- 같은 이메일의 UP 회원이 있을 때 Google 가입과 로그인이 되는지 테스트합니다.

### 관리자 OTP (django-otp)

- OTP 연결은 `otp_totp_totpdevice`에 저장합니다. `confirmed`가 참이면 등록이 끝난 것입니다.
- 이번 로그인에서 OTP를 통과했는지는 세션으로 확인합니다.
- OTP 비밀 값은 화면, API, 로그에 내보내지 않습니다.

## 4. 동의

### `accounts_consentversion`

| 칸 | 내용 |
|---|---|
| `kind` | `terms` 이용약관 / `privacy` 개인정보 / `recording_ai` 녹음·외부 AI |
| `version` | 예: `v1`. 같은 종류 안에서 중복 금지 |
| `content_en`, `content_ko`, `content_zh` | 언어별 문구 |
| `effective_at` | 적용 시작 시각 |

이미 쓴 문구는 고치지 않고 새 버전을 추가합니다.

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
- 지금 적용 중인 버전에 동의했고 `withdrawn_at`이 비어 있으면 유효합니다.

## 5. 연습 기록

상태가 바뀌는 순서는 [backend.md](backend.md) 6장, 응답 형식은 [api.md](api.md)를 봅니다.

### `practice_attempt`

녹음을 제출할 때 만듭니다. Discard하거나 다시 녹음한 것은 저장하지 않습니다. (✅)

| 칸 | 내용 |
|---|---|
| `id` | `attemptId`. UUID |
| `user` | 회원 |
| `consent_record` | 처음 제출할 때 유효했던 `recording_ai` 동의 기록. 바꾸지 않음 |
| `processing_consent_record` | 지금 분석에 적용되는 동의 기록. 처음에는 `consent_record`와 같음 |
| `motion_id` | 동작 ID |
| `level` | `beginner` / `intermediate` / `advanced` |
| `save_original` | Save & get feedback은 참, Feedback only는 거짓 |
| `request_key` | 화면이 보낸 요청 번호. 같은 회원 안에서 중복 금지 |
| `status` | `queued` / `processing` / `completed` / `deferred` / `failed` (✅) |
| `run_no` | 실행 번호. 1부터 시작, 다시 `queued`가 되면 1 증가 |
| `rubric_version` | 이번 실행에 쓸 평가 기준 버전. `queued`가 될 때 정하고 분석 중에는 바꾸지 않음 |
| `failure_reason` | `ai_error` 재시도 가능 / `consent_withdrawn`, `account_deletion` 재시도 불가 |
| `created_at`, `updated_at` | 제출 시각, 마지막 변경 시각 |

- 두 동의 칸에는 본인의 동의만 연결합니다. 분석과 재시도 전에는 `processing_consent_record`가 아직 유효한지 확인합니다.
- 재시도할 때 동의를 새로 받았다면 `processing_consent_record`만 새 기록으로 바꿉니다.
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
| `duration_ms` | 서버가 확인한 실제 파일 길이. 60초(60000) 이내 (✅) |
| `expires_at` | 자동 삭제 예정 시각. 비울 수 있음 |
| `deleted_at` | 실제 삭제 시각 |

| 상황 | 바뀌는 것 |
|---|---|
| 제출 | `temp`로 저장 |
| Save: 분석 완료, 보류, AI 오류 | 보관 폴더로 옮기고 `original`로 변경 |
| Feedback only: 분석 완료 | 파일을 지우고 `deleted_at` 기록 |
| Feedback only: 보류, AI 오류 | `temp`로 두고 정한 기간 뒤 삭제 |
| 동의 철회, 탈퇴로 중단 | Save를 골랐어도 `original`로 옮기지 않음. 승인된 개인정보 처리 기준을 먼저 따름 (⬜ 삭제 시점) |

S3 작업이 실패하면 DB를 성공으로 바꾸지 않습니다.

| 작업 | 순서 |
|---|---|
| 이동 | 보관 폴더에 복사 → 복사 확인 → DB의 `kind`, `s3_key`를 바꾸고 예전 위치를 `cleanup_key`에 저장 → 임시 파일 삭제 → `cleanup_key` 비움 |
| 삭제 | S3에서 삭제 → 성공하면 `deleted_at` 기록 |

| 실패한 곳 | 처리 |
|---|---|
| 복사 | DB는 `temp` 그대로 둠. 같은 위치로 다시 복사 |
| 임시 파일 삭제 | `cleanup_key`를 남겨 두고 다시 삭제 |
| 파일 삭제 | `deleted_at`을 비워 두고 다시 삭제 |

녹음 길이는 세 곳에서 확인합니다.

| 위치 | 기준 |
|---|---|
| 화면 | 60초 제한과 자동 종료. 방식은 [frontend.md](frontend.md)에서 정함 |
| 서버 | 업로드된 파일의 실제 길이 확인. 화면이 보낸 값을 믿지 않음 |
| DB | `duration_ms` 허용 범위 제약 |

허용 오차와 60초를 넘은 파일의 처리는 ⬜ 미정입니다. 오차를 허용하면 DB 제약도 함께 바꿉니다.

`original`이고 `deleted_at`이 비어 있을 때만 재생할 수 있습니다.

### `practice_transcript`

`completed`와 `deferred`일 때 저장합니다. 연습 하나에 하나만 두고, 다시 분석하면 같은 줄을 바꿉니다.

| 칸 | 내용 |
|---|---|
| `attempt` | 연습 |
| `text` | STT가 만든 글 |
| `confirmed_text` | 판정 보류 때 회원이 확인한 글. ⬜ 필요 여부 |
| `stt_model` | 사용한 STT 모델 이름과 버전 |

다시 분석해서 새 STT 결과가 나오면 기존 `confirmed_text`와 다를 수 있습니다. 유지할지 비울지는 ⬜ 미정이며 [ai.md](ai.md)와 함께 정합니다.

### `practice_evaluationresult`

`completed`일 때만 저장합니다. 상태 변경과 결과 저장은 한 트랜잭션으로 처리합니다.

| 칸 | 내용 |
|---|---|
| `attempt` | 연습. 하나에 결과 하나 |
| `run_no` | 결과를 만든 실행 번호 |
| `overall_score` | 종합 점수. 0~100 |
| `criteria` | 4개 기준의 점수와 이유. api.md와 같은 JSON |
| `correction` | 고친 문장 |
| `rubric_version` | 평가 기준 버전 (✅). 연습 기록의 값과 같아야 저장 |
| `evaluation_model` | 사용한 평가 모델 이름과 버전 |
| `prompt_version` | 사용한 프롬프트 버전 |
| `created_at` | 저장 시각 |

모델과 프롬프트 버전은 서버에만 저장하고 회원 화면에는 보내지 않습니다. 실행마다 이력을 남기는 테이블은 만들지 않습니다.

## 6. 점수와 잔디

테이블을 만들지 않고 조회할 때 계산합니다.

| 보여 줄 것 | 계산 |
|---|---|
| 최근 점수, 최근 5회 평균 | `completed` 기록의 `overall_score` (✅) |
| 최고 점수 | 위와 같음 (✅). 기간은 ⬜ |
| 잔디 12주 | 날짜별 제출 횟수. 실패한 연습도 포함. 기준 시간대는 ⬜ |
| 연속 연습 일수 | ⬜ 계산 규칙 |

## 7. 탈퇴

### `accounts_deletionrequest`

| 칸 | 내용 |
|---|---|
| `user` | 회원. 요청은 하나만 |
| `status` | `received` 접수 / `processing` 처리 중 / `partial_failed` 일부 실패 / `completed` 완료 |
| `requested_at` | 요청 시각 |
| `scheduled_at` | 삭제 예정 시각. 비울 수 있음 |
| `started_at`, `completed_at` | 시작, 완료 시각 |
| `handled_by` | 처리한 관리자 |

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
| 1 | `recording` | 녹음 원본, 임시 녹음 (`s3_key`, `cleanup_key`의 파일 모두) |
| 2 | `practice` | 전사문, 평가 결과, 연습 기록 |
| 3 | `chat` | 챗봇 대화 (저장하는 경우) |
| 4 | `inquiry` | 문의 |
| 5 | `profile` | 이메일, 이름, Google 연결 정보, 세션, OTP |

- `recording`이 `success`가 되기 전에는 `practice`를 지우지 않고 `pending`으로 둡니다. 파일 위치가 연습 기록에 있기 때문입니다.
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
| 로그인 세션 | 삭제 처리를 시작할 때 모두 종료 | 🟡 |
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
| 너무 긴 녹음 | `duration_ms`는 1~60000 |
| 잘못된 실행 번호 | 연습의 `run_no`는 1 이상 |
| 잘못된 난이도 | `beginner`, `intermediate`, `advanced`만 |
| 잘못된 회원 유형 | `student`, `general`, 빈칸(관리자)만 |
| 잘못된 언어 | `en`, `ko`, `zh`만 |
| 같은 문구 버전 두 번 | `kind` + `version` 중복 금지 |
| 같은 동의 두 번 | `withdrawn_at`이 빈 줄은 `user` + `consent_version` 중복 금지 |
| 탈퇴 요청 두 번 | 탈퇴 요청의 `user` 중복 금지 |
| 삭제 항목 두 번 | `request` + `item` 중복 금지 |
| 관리자 이메일 없음 | `is_staff`가 참이면 `email` 필수 |
| 관리자 이메일 중복 | `is_staff`가 참이면 이메일 중복 금지 (대소문자 구분 없음) |
| 회원 줄 삭제 | 연결된 기록이 있으면 거절 (`PROTECT`) |

## 9. 만드는 순서

1. `accounts_user`. 다른 모든 마이그레이션보다 먼저 만듭니다. (✅) allauth 설정도 이때 넣습니다.
2. 동의 2개
3. 연습 기록 4개
4. OTP
5. 탈퇴 2개

## 10. 미정

| 항목 | 영향받는 곳 |
|---|---|
| 앱 폴더 이름 | 테이블 이름 앞부분 (첫 마이그레이션 전에 결정) |
| 동작 ID 형식 | `motion_id` |
| 판정 보류 때 전사문 수정, 재시도 때 확인한 글 유지 여부 | `confirmed_text` |
| 녹음 길이 허용 오차, 60초를 넘은 파일 처리 | `duration_ms` 제약 |
| 임시 녹음과 원본 보관 기간 | `expires_at` |
| 탈퇴 유예 기간, 접수 후 취소 | `scheduled_at`, 탈퇴 `status` |
| 동의 철회 때 기존 녹음 삭제 시점 | `practice_recording` |
| 탈퇴 후 회원 줄, 동의 이력, 탈퇴 이력 보관 (기관 승인) | 7장 |
| 외부 AI 업체와 백업 데이터 처리 (기관 승인) | 7장 |
| 평가 기준 원본을 둘 저장소 | `rubric_version` |
| 챗봇 대화 저장 | 삭제 항목 `chat` |
| 마케팅 동의 | 동의 `kind` |
| 최고 점수 기간, 잔디 시간대, 연속 일수 | 6장 계산 |

보관 기간이 승인되기 전에는 테스트 데이터만 씁니다. (✅)
