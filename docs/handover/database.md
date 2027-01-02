# DB 구조와 권한 관리

칸의 뜻과 규칙은 [database.md](../policies/database.md)에 있습니다. 여기에는 **실제로 만들어진 테이블**과 계정, 권한, 바꾸는 방법을 적습니다.

## PostgreSQL 테이블

```mermaid
erDiagram
  accounts_user ||--o{ accounts_consentrecord : "동의"
  accounts_consentversion ||--o{ accounts_consentrecord : "문구 버전"
  accounts_user ||--o{ accounts_deletionrequest : "탈퇴 요청"
  accounts_user ||--o{ accounts_deletioncode : "본인 확인 코드"
  accounts_user ||--o| accounts_adminotp : "관리자 OTP"
  accounts_user ||--o{ accounts_adminlog : "관리자 활동"
  accounts_user ||--o{ practice_attempt : "연습"
  accounts_consentrecord ||--o{ practice_attempt : "녹음 동의"
  practice_attempt ||--o| practice_recording : "녹음 위치"
  practice_attempt ||--o| practice_evaluationresult : "평가 결과"
  accounts_user ||--o{ contents_inquiry : "문의"
```

| 테이블 | 내용 | 코드 |
|---|---|---|
| `accounts_user` | 회원과 관리자 | `backend/accounts/models.py` |
| `accounts_consentversion`, `accounts_consentrecord` | 동의 문구 버전, 동의 기록 | 위와 같음 |
| `accounts_loginattempt` | 로그인 시도 횟수. ID와 IP는 바꾼 값만 저장 | 위와 같음 |
| `accounts_deletionrequest`, `accounts_deletioncode` | 탈퇴 요청, 이메일 코드의 해시 | 위와 같음 |
| `accounts_adminotp`, `accounts_adminlog` | 암호화한 OTP 키, 관리자 활동 기록 | 위와 같음 |
| `practice_attempt` | 연습 1번. 번호는 UUID | `backend/practice/models.py` |
| `practice_recording` | 녹음 파일의 위치와 만료 시각. 파일은 DB에 없음 | 위와 같음 |
| `practice_evaluationresult` | 점수, 항목별 이유, 고친 문장 | 위와 같음 |
| `contents_faq` | FAQ. 영어 필수, 한국어·중국어는 선택 | `backend/contents/models.py` |
| `contents_manual_revision` | 교재 판본. 추출 결과, 상태, 임베딩 모델, 회원 공개와 외부 AI 승인 시각. 저장하고 바꾸는 코드는 `backend/contents/manual_load.py` | `backend/contents/models.py` |
| `contents_manual_embedding` | 교재 글의 임베딩 보관함. 모델과 버전, 글의 해시로 찾음. 글은 없음 | 위와 같음 |
| `contents_inquiry` | 문의와 답변. 앱은 `inquiries` | `backend/inquiries/models.py` |
| `django_session`, `usersessions_usersession` | 로그인 세션, 회원별 세션 목록 | Django, allauth |
| `socialaccount_*`, `account_*` | Google 연결 정보와 이메일 | allauth |

정책 문서에는 있지만 **아직 만들지 않은 테이블**: `practice_transcript`(전사문), `accounts_deletionitem`(삭제 항목별 결과)

### DB가 직접 막는 것

서버 코드에 실수가 있어도 잘못된 값이 저장되지 않게 DB 제약을 함께 둡니다. 전체 목록은 [database.md](../policies/database.md) 8장입니다.

- 같은 요청 번호로 두 번 제출, 연습 하나에 결과 두 개
- 관리자가 아닌데 회원 유형이 없는 활성 계정, 관리자 이메일 중복
- 7일이 지나기 전의 삭제 시작
- 저장한 동의 문구의 수정, 관리자 활동 기록의 수정과 삭제 (DB 트리거)

## Neo4j

회원 정보는 넣지 않습니다.

| 노드 | 내용 | 쓰는 곳 |
|---|---|---|
| `Motion:ManagedContent` | 관리자가 등록한 동작. `motion_id`, 이름, 기구, 교재명·판본, 큐잉 문구, 영상 주소, 공개 여부 | 관리자·회원 콘텐츠 API |
| `Textbook`, `Chapter`, `Motion` 등 | 교재, 동작, 나눈 글과 출처 | 합성 데이터로 시험하는 명령만 (`backend/contents/neo4j_ingestion.py`) |

- PostgreSQL의 `practice_attempt.motion_id`에는 동작 ID를 글자로만 저장합니다. 두 DB 사이에는 외래 키가 없습니다.
- 처음 연결하면 `manage.py prepare_content_catalog`로 ID 중복을 막는 제약을 만듭니다.

## 계정과 권한

### AWS 개발 DB

| 계정 | 권한 | 비밀번호를 아는 곳 |
|---|---|---|
| `up_admin` | RDS 관리. DB와 계정을 만들 때만 | Parameter Store. 서버는 읽을 수 없음 |
| `pilates_migrate` | DB 주인. 테이블을 만들고 바꿈 | Parameter Store. 서버는 읽을 수 없고 배포하는 사람이 입력 |
| `pilates_app` | 데이터 읽기·쓰기만. 테이블을 바꿀 수 없고 `django_migrations`는 읽기만 | Parameter Store. 서버가 읽음 |
| `dev_test_data` | 로그인할 수 없는 표시용 권한. 있어야 가짜 데이터를 만들 수 있음 | 없음. 개발 DB에만 만듦 |

- **나눈 이유**: 서버가 뚫려도 테이블을 지우거나, 트리거를 끄거나, 마이그레이션 기록을 속일 수 없습니다.
- 계정은 `sudo up-setup-db`([setup_db.py](../../infra/aws/server/setup_db.py))가 만듭니다. 다시 실행하면 데이터는 그대로 두고 비밀번호와 권한만 맞춥니다.
- 녹음 S3는 `practice_recording`의 위치로 찾습니다. DB를 복원하면 [버킷과 다시 연결](../../infra/aws/README.md#db를-복원한-뒤)해야 녹음의 저장, 재생, 정리가 다시 됩니다.
- `pilates_app`에는 `accounts_adminlog`의 수정·삭제 권한도 있습니다. 실제 수정과 삭제는 트리거가 막습니다. 정책의 "추가와 조회 권한만"은 운영 DB를 만들 때 맞춰야 합니다.

### 로컬 DB

`pilates_app` 하나로 마이그레이션까지 합니다. AWS와 달리 테이블을 바꿀 수 있고 테스트용 DB도 만듭니다. 로컬에서 되는 명령이 AWS에서는 권한 오류가 날 수 있습니다.

### 데이터를 볼 수 있는 사람

회원은 자기 것만, 관리자는 회원 조회 화면의 항목만 봅니다. 기준은 [security.md](../policies/security.md) 3장입니다.

## 구조를 바꿀 때

1. 모델을 고치고 마이그레이션 파일을 만들어 같은 PR에 넣습니다. 이미 병합된 마이그레이션 파일은 고치지 않습니다.
2. 이전 코드가 바뀐 DB에서도 동작하는지 봅니다. 칸 삭제나 이름 변경은 두 번에 나눠 배포합니다.
3. AWS에는 `sudo up-deploy dev --migrate`로 적용합니다. 위험한 변경은 확인 없이는 배포가 거절됩니다. 데이터가 있는 DB에 `practice.0002`(녹음 최대 120초)를 적용할 때도 제약을 바꾸므로 `--reviewed`가 필요합니다.
4. 새 테이블에 회원 정보가 있으면 탈퇴 때 지울 항목에도 넣습니다.
5. 테이블이나 칸을 추가하면 [한글 주석](#테이블과-칸의-한글-주석)도 같은 PR에 넣습니다. 빠지면 자동 테스트가 실패합니다.

나누는 방법과 위험한 변경의 기준은 [infra/aws/README.md](../../infra/aws/README.md)의 "코드 교체와 마이그레이션", 규칙은 [backend.md](../policies/backend.md) 4장에 있습니다.

`accounts.0010`(활동 기록에 `operation_id`와 결과 값 `started`, `unknown`, `operation_id`별 시작·결과 부분 고유 제약 추가)도 제약을 바꾸므로 `--reviewed`가 필요합니다. 기존 줄은 바뀌지 않고 이전 코드도 새 구조에 기록할 수 있어, 문제가 있으면 코드만 되돌립니다. `started`나 `unknown` 줄이 생긴 뒤에는 마이그레이션을 0009로 되돌릴 수 없습니다(제약에 걸려 전체가 취소됨). 감사 기록은 지우지 않으므로 DB는 그대로 둡니다. 새 코드를 마이그레이션 없이 실행하면 콘텐츠 저장이 500으로 끝나고 콘텐츠는 바뀌지 않습니다.

바꾸지 않는 설정이 두 가지 있습니다. `AUTH_USER_MODEL`과 `ACCOUNT_UNIQUE_EMAIL`은 첫 마이그레이션의 결과를 정하므로, 바꾸면 기존 DB와 맞지 않습니다.

## 테이블과 칸의 한글 주석

`public` 스키마의 모든 테이블과 칸에 PostgreSQL 주석(`COMMENT ON`)이 있습니다. Django와 allauth가 만든 테이블도 포함합니다. DBeaver에서는 테이블의 Comment 칸에서 봅니다. 보이지 않으면 새로 고침(F5)을 합니다.

| 무엇 | 어디 |
|---|---|
| 주석 내용 | [accounts/migrations/0011_db_comments.py](../../backend/accounts/migrations/0011_db_comments.py). 이후에 바꾼 것은 그 뒤의 마이그레이션 |
| 빠진 주석을 찾는 테스트 | [config/test_db_comments.py](../../backend/config/test_db_comments.py). 주석이 없거나 한글이 없으면 실패 |

### 주석을 추가하거나 고칠 때

이미 병합된 `0011`은 고치지 않습니다. 새 칸은 그 칸을 만드는 마이그레이션에, 설명만 고칠 때는 새 마이그레이션(`makemigrations 앱 --empty -n 이름`)에 아래처럼 적습니다.

```python
migrations.RunSQL(
    "COMMENT ON COLUMN public.practice_attempt.memo IS '회원이 적은 메모'",
    "COMMENT ON COLUMN public.practice_attempt.memo IS NULL",  # 설명을 고칠 때는 이전 설명을 적는다.
),
```

- `0011`은 주석이 없던 곳에만 넣고, 되돌릴 때는 자기가 넣은 문구만 지웁니다. 직접 적어 둔 다른 주석은 그대로 남으므로, 그런 DB에서는 문구가 저장소와 다를 수 있습니다.
- **롤백 예외**: 직접 적은 주석이 `0011`의 문구와 완전히 같으면 구분할 수 없어서, `0010`으로 되돌릴 때 함께 지워집니다. 다시 `migrate`하면 같은 문구가 들어갑니다.
- 테이블은 `COMMENT ON TABLE public.테이블 IS '설명'`입니다. 외래 키의 칸 이름은 `user`가 아니라 `user_id`입니다.
- Django나 allauth를 올려서 테이블이나 칸이 늘어도 테스트가 실패합니다. 패키지의 파일은 고치지 않고 `accounts`에 새 마이그레이션을 만들며, `dependencies`에 그 패키지의 마이그레이션을 적습니다.
- 비밀 값, 개인정보, 교재 내용은 주석에 적지 않습니다.

### 테이블이나 칸을 삭제하거나 이름을 바꿀 때

`0011`은 실행될 때 주석을 달 테이블과 칸이 모두 원래 이름으로 있어야 합니다. 새 DB에서 삭제나 이름 변경이 먼저 실행되면 `0011`이 "does not exist" 오류로 멈춥니다. 그래서 항상 `0011` 뒤에 실행되게 합니다.

| 바꾸는 곳 | 방법 |
|---|---|
| `accounts` | 따로 할 일이 없음. `makemigrations`가 순서를 이어 줌 |
| `practice`, `contents`, `inquiries` | 삭제하거나 이름을 바꾸는 마이그레이션의 `dependencies`에 `("accounts", "0011_db_comments")`를 직접 추가 |
| Django나 allauth를 올릴 때 | 패키지의 파일은 고치지 않음. `accounts`에 새 마이그레이션을 만들고 `run_before = [("패키지 앱", "삭제하는 마이그레이션")]`을 적음 |

```python
dependencies = [
    ("practice", "0002_recording_duration_120s"),
    ("accounts", "0011_db_comments"),  # 주석을 넣은 뒤에 칸을 지운다.
]
```

- 의존성을 빠뜨려도 `migrate`로 전체를 실행하면 우연히 통과할 수 있습니다. 빈 DB에서 `python manage.py migrate 바꾼_앱`을 먼저 실행하고 `python manage.py migrate`를 실행해, 둘 다 성공하는지 확인합니다.
- 이름을 바꾸면 주석은 그대로 따라갑니다. 뜻이 달라졌으면 주석도 새로 적습니다.

### 모델의 `db_comment`를 쓰지 않은 이유

- 자동으로 생긴 `id`, Django에서 물려받은 회원 칸, 연결 테이블, 패키지의 테이블에는 바로 쓸 수 없습니다. 188개 중 97개입니다.
- 이미 있는 칸에 쓰면 Django 5.2가 `COMMENT`와 함께 `ALTER COLUMN ... TYPE`도 실행합니다. 형식은 같지만, 저장된 제약의 표현이 달라지는 것을 확인했습니다. `COMMENT ON`만 실행하면 테이블 구조가 바뀌지 않습니다.

### AWS에 적용할 때

- 빈 DB에는 `sudo up-deploy dev --migrate`로 다른 마이그레이션과 함께 적용됩니다.
- `contents.0003`, `0004`는 빈 테이블과 한글 설명만 추가합니다. 설명을 SQL로 넣어서 배포 도구가 `--reviewed`를 요구합니다.
- 이미 쓰는 DB에 `accounts.0011`을 적용할 때는 `--migrate --reviewed`가 필요하고 서버가 잠시 멈춥니다. 데이터와 구조를 바꾸지 않지만, 배포 도구는 SQL의 내용을 구분하지 않고 모두 확인하게 합니다.
- 테이블의 주인인 `pilates_migrate`만 주석을 바꿀 수 있습니다. 이전 코드도 그대로 동작합니다.
