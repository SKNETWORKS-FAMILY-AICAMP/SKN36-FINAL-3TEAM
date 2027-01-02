# 백엔드 로컬 실행

Python 3.13, uv, PostgreSQL을 사용합니다. 아래 명령은 프로젝트 루트에서 PowerShell로 실행합니다.

## 처음 한 번만

### 1. 패키지 설치

```powershell
uv sync
```

### 2. `.env` 만들기

```powershell
Copy-Item backend/.env.example backend/.env
uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
```

`backend/.env`를 열어 값을 채웁니다.

- `DJANGO_SECRET_KEY`: 위 명령으로 나온 값
- `POSTGRES_PASSWORD`: 직접 정한 비밀번호. 영문과 숫자만 쓰고 따옴표는 넣지 않습니다.
- `POSTGRES_PORT`: 도커를 쓰면 `5433`, 직접 설치한 PostgreSQL을 쓰면 `5432`

`.env`는 GitHub에 올리지 않습니다. 같은 이름의 환경변수가 PowerShell에 이미 있으면 `.env`보다 먼저 쓰입니다.

### 3. PostgreSQL 준비

아래 두 방법 중 **하나만** 합니다.

**방법 A. 도커**

Docker Desktop을 켜고 실행합니다. `.env`의 이름과 비밀번호로 빈 DB가 자동으로 만들어집니다. 10초쯤 기다린 뒤 4번으로 갑니다.

```powershell
docker compose -f backend/docker-compose.yml up -d
```

- 다음부터는 Docker Desktop을 켜면 DB도 같이 켜집니다. 데이터는 남아 있습니다.
- 비밀번호는 처음 켤 때 정해집니다. 나중에 `.env`만 바꾸면 접속되지 않습니다.

**방법 B. 직접 설치한 PostgreSQL**

관리자(`postgres`)로 접속해 **한 줄씩** 실행합니다. `SQL Shell (psql)`, pgAdmin, DBeaver 중 편한 것을 씁니다. 비밀번호는 `.env`에 적은 값과 같게 합니다.

```sql
CREATE ROLE pilates_app WITH LOGIN CREATEDB PASSWORD '.env에 적은 비밀번호';
CREATE DATABASE pilates_dev OWNER pilates_app;
```

`CREATEDB`는 테스트할 때 임시 DB를 만드는 데 필요합니다. 로컬 개발용 계정에만 줍니다.

### 4. 마이그레이션 적용

```powershell
uv run python backend/manage.py migrate
```

`InconsistentMigrationHistory` 오류가 나면 회원 모델 없이 `migrate`한 DB입니다. 기존 DB를 지우지 말고, 새 이름으로 빈 DB를 만들어 `.env`의 `POSTGRES_DB`를 바꿉니다.

### 5. 테스트 회원 만들기 (선택)

```powershell
uv run python backend/manage.py create_test_data
```

가짜 회원 2명과 테스트용 동의 문구를 만들고, 비밀번호를 처음 만들 때 한 번만 보여 줍니다. 이미 있는 회원과 동의 문구는 바꾸지 않습니다.

로컬에서는 아래 세 조건을 모두 만족할 때만 실행됩니다.

- `DJANGO_DEBUG=True`
- `POSTGRES_HOST`가 내 컴퓨터(`127.0.0.1` 또는 `localhost`)
- `TEST_DATA_DB`가 `POSTGRES_DB`와 같음. **실제 회원이 없는 테스트 전용 DB일 때만** `backend/.env`에 적습니다.

공용 개발 서버(`DJANGO_DEBUG=False`)에서는 `TEST_DATA_HOST`, `TEST_DATA_DB`, DB 권한 `dev_test_data`가 모두 있어야 합니다. 설명은 [infra/aws/README.md](../infra/aws/README.md)의 "DB"에 있습니다. 운영에서는 세 가지를 모두 두지 않습니다.

`이미 있어서 그대로 둠`이 나온 아이디는 실제 회원일 수 있습니다. **비밀번호를 재설정하지 않습니다.** 테스트 회원이 필요하거나 비밀번호를 잊었으면, 새 이름으로 빈 DB를 만들어 `.env`의 `POSTGRES_DB`와 `TEST_DATA_DB`를 바꾸고 `migrate`부터 다시 합니다. 도커를 쓰면 빈 DB는 이렇게 만듭니다.

```powershell
docker exec pilates-db createdb -U pilates_app pilates_local_test
```

### 6. 테스트 연습 기록 만들기 (선택)

연습 기록에는 회원의 녹음 동의가 필요합니다. 명령이 대신 동의하지 않으므로 화면에서 먼저 동의합니다.

1. 아래 "화면과 연결"대로 `frontend/.env.development.local`과 `backend/.env`를 맞추고 서버를 켭니다.
2. `UP-TEST-001`로 로그인해 약관에 동의합니다.
3. **연습 → 리포머 → Footwork (Parallel Heels)** 를 골라 연습을 시작하고, 녹음 동의 화면에서 동의합니다.
4. 실행합니다.

   ```powershell
   uv run python backend/manage.py create_test_practice
   ```

`UP-TEST-001`에 가짜 연습 기록 9개를 만듭니다. 동작 ID, 점수, 평가 기준 버전은 모두 지어낸 값입니다.

- 다시 실행해도 기록이 늘지 않고, 이미 있는 기록은 바꾸거나 지우지 않습니다.
- 5번의 조건에 더해, 회원 정보가 `create_test_data`가 만든 값과 모두 같고 테스트용 문구에 한 동의가 유효할 때만 실행됩니다.
- `UP-TEST-002`는 기록이 없는 화면을 확인할 때 씁니다. 기록이 있으면 지우지 않고 알려 줍니다.

## 화면과 연결

테스트 회원을 만든 뒤 `frontend/.env.development.local` 파일에 아래처럼 적고 프론트엔드 개발 서버를 다시 켭니다. 이 파일은 GitHub에 올라가지 않아 다른 사람의 화면은 바뀌지 않습니다.

```text
VITE_USE_MOCK=false
```

동작 목록은 콘텐츠 API에서 받습니다. 로컬 Neo4j를 쓰지 않으면 `backend/.env`의 `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`를 **모두 비우고** Django를 다시 켭니다. 그러면 시험용 동작 1개(`reformer-001`)가 나옵니다. 하나라도 적혀 있는데 연결되지 않으면 목록을 불러오지 못합니다(503). Neo4j를 쓰는 방법은 아래 "관리자 콘텐츠 등록·수정"에 있습니다.

- `http://localhost:5173/login`에서 테스트 회원으로 로그인합니다. 처음에는 약관 동의 화면이 나옵니다.
- 실제로 연결된 것은 로그인, 로그아웃, 동의, 언어 변경, 마이페이지, 연습 기록, 탈퇴 요청과 취소, 콘텐츠 목록·검색·상세, FAQ, 문의입니다. 챗봇도 실제 서버를 부르고, 준비는 아래 "회원용 챗봇 API 로컬 검증"에 있습니다. Google 로그인은 아래 설정을 해야 켜집니다. 기록을 누르면 나오는 피드백 화면은 만들기 전이라 "준비 중"으로 나옵니다.
- 탈퇴를 요청해도 데이터는 지워지지 않습니다. 다시 로그인하면 "탈퇴 중" 화면에서 취소할 수 있습니다.
- 로그인과 탈퇴 본인 확인을 합쳐 비밀번호를 5번 틀리면 5분 동안 둘 다 할 수 없습니다.
- 가짜 서버로 돌아가려면 이 줄을 지웁니다.

만료된 기록은 저절로 모두 지워지지 않습니다. 운영에서는 아래 명령을 예약해 실행합니다. 로컬에서는 필요 없습니다.

| 명령 | 지우는 것 | 주기 |
|---|---|---|
| `uv run python backend/manage.py clear_login_attempts` | 1시간이 지난 로그인 시도 기록 | 1시간마다 |
| `uv run python backend/manage.py clearsessions` | 만료된 세션. 끝난 가입 대기의 이름과 이메일도 여기서 지움 | 1시간마다 |

## 녹음 파일 (개발용)

`backend/.env`에 `RECORDING_STORAGE=local`을 적으면 녹음을 `backend/recordings` 안에 **DB마다 다른 폴더**(`db-…`)로 저장합니다. 이 폴더는 GitHub에 올라가지 않습니다. **직접 만든 테스트 녹음만** 저장합니다.

```powershell
uv run python backend/manage.py clear_recordings
uv run python backend/manage.py clear_recordings --delete
```

서버의 상태 확인은 `--count-overdue`를 씁니다. 48시간이 지난 임시 파일의 수만 보여 주고 아무것도 바꾸지 않습니다.

첫 명령은 지금 DB의 폴더와 정리할 개수만 보여 주고, `--delete`를 붙이면 실제로 옮기고 지웁니다. `--delete`는 "5. 테스트 회원 만들기"의 세 조건을 모두 만족하는 로컬 테스트 DB에서만 됩니다.

- 정리 명령은 지금 연결된 DB의 폴더만 봅니다. 다른 DB의 폴더와 `backend/recordings` 바로 아래에 있던 파일은 옮기거나 지우지 않습니다.
- `POSTGRES_HOST`나 `POSTGRES_PORT`를 바꾸거나 DB를 새로 만들면 폴더도 새로 생깁니다. `localhost`와 `127.0.0.1`도 다른 폴더입니다. 예전 녹음은 예전 폴더에 그대로 있고, 새 폴더에서는 재생되지 않습니다.
- 더 쓰지 않는 폴더는 저절로 지워지지 않습니다. 필요 없으면 확인한 뒤 직접 지웁니다.

배포한 서버는 폴더 대신 S3에 저장합니다. `RECORDING_STORAGE=s3`와 `RECORDING_BUCKET`은 `infra/aws/05-recordings.yaml`이 넣으므로 `.env`에 적지 않습니다. 로컬에서 `s3`를 적으면 저장소가 없는 것으로 처리합니다. 만들기, 확인, 정리는 [infra/aws/README.md](../infra/aws/README.md#녹음)를 봅니다.

| 코드 | 하는 일 |
|---|---|
| `practice/recordings.py` | 저장, 보관으로 이동, 삭제, 정리할 녹음 찾기. 저장소가 무엇이든 같음 |
| `practice/storage.py` | 저장소 고르기, 로컬 폴더, 재생 주소의 서명 |
| `practice/s3.py` | S3에 읽고 쓰기, 오류 구분 |
| `practice/bucket_owner.py` | 버킷이 지금 DB의 것인지 확인 |

S3 테스트(`practice/test_s3.py`)는 로컬용 테스트를 가짜 S3(`moto`)에서 한 번 더 실행합니다. AWS에 연결하지 않고 계정도 필요 없습니다.

### 녹음 제출부터 결과까지 확인 (개발용)

녹음 제출, 결과 조회, 다시 분석 API는 형식이 확정되기 전이라 **"5. 테스트 회원 만들기"의 세 조건을 모두 만족하는 DB에서, 그 명령이 만든 테스트 회원만** 쓸 수 있습니다. 운영을 포함해 나머지는 모두 404입니다.

1. `backend/.env`에 `RECORDING_STORAGE=local`을 적고, "6. 테스트 연습 기록 만들기"의 1~3번대로 로그인하고 녹음에 동의합니다.
2. `http://localhost:5173/dev`의 **녹음 제출과 결과**에서 **제출**을 누릅니다. 파일을 고르지 않으면 1초짜리 시험 소리를 보냅니다.
3. 화면에 나온 `run_test_evaluation` 명령 중 하나를 새 PowerShell 창에서 실행합니다. 연습 번호와 실행 번호(`--run-no`)가 이미 들어 있습니다.
4. **결과 새로고침**을 누릅니다. 실패로 끝냈으면 **다시 분석**도 나옵니다. 다시 분석하면 실행 번호가 바뀌므로 새로 나온 명령을 씁니다.

Mock에서는 명령 없이 난이도로 결과를 고릅니다. 초급은 완료, 중급은 판정 보류, 고급은 실패입니다.

- 테스트 DB, 테스트 회원, 테스트용 녹음 동의, 녹음 저장소는 요청을 받을 때와 저장하기 직전에 모두 확인합니다. 같은 요청 번호로 다시 온 제출도 같습니다. 하나라도 다르면 저장하지 않습니다.
- 같은 요청 번호로 다른 녹음이 오면 409로 거절합니다. 처음 녹음이 지워졌거나 파일이 없어 비교할 수 없으면, 길이가 같아도 409로 거절하고 기존 연습 번호를 알려 줍니다. 저장소에 문제가 있으면 503입니다.
- 명령은 번호를 적은 연습의 그 실행 하나만 끝냅니다. 실행 번호가 다르면 아무것도 바꾸지 않습니다. 테스트 회원의 연습이 아니면 없는 번호와 똑같이 답하고 아무것도 바꾸지 않습니다.
- 점수, 항목, 문장은 모두 지어낸 값입니다. 녹음을 열거나 외부로 보내지 않습니다. 저장한 결과의 `evaluation_model`은 `test-only`입니다.
- 녹음은 16kHz, 모노, 16비트 PCM WAV만 받습니다. 120초, 12MiB(12,582,912바이트)까지입니다. 이미 저장한 녹음은 다시 확인하지 않습니다.
- 새 연습은 평가 기준 `v0.5-test`를 쓰고, 종합 점수는 서버가 5개 항목의 가중합으로 계산합니다. 예전 버전의 기록은 바꾸지 않습니다. 다만 실패한 예전 연습을 다시 분석하면 `v0.5-test`로 바뀝니다.
- 다시 분석은 3번까지입니다. 항목, 비중, 횟수, 시간은 파일럿 제안이며 `practice/rubric.py`에 모아 두었습니다.
- 실행 180초를 넘으면 외부 AI로 더 보내지 않고 결과도 저장하지 않습니다. 작업이 멈춰 버린 연습과 대기 120초를 넘은 연습은 정기 작업이 `fail_late()`를 불러야 끝납니다. 정기 작업은 아직 없습니다.
- 전사문은 테이블이 없어 응답에 넣지 않습니다.

임시 코드를 지우는 때는 아래와 같습니다.

| 임시 코드 | 지우는 때 |
|---|---|
| `practice/views.py`의 `TestMember`, `TestOnlyMixin`, `check_test_only`, 테스트 동작 | `docs/policies/api.md` 5장이 확정되고 실제 평가를 연결할 때 |
| `run_test_evaluation` 명령 | 실제 STT와 AI 평가를 연결할 때 |
| `create_test_practice.py`의 `require_test_practice` | 위 둘을 모두 지울 때 |
| `/dev`의 `AttemptPanel` | 녹음 화면과 피드백 화면을 API에 연결할 때 |

## 서버 실행

```powershell
uv run python backend/manage.py runserver 127.0.0.1:8000
```

dev를 새로 받았을 때는 먼저 `uv sync`와 `migrate`를 실행합니다.

## Google 로그인과 이메일 코드

`.env`에 아무것도 적지 않으면 Google 로그인만 막히고 나머지는 그대로 쓸 수 있습니다.

1. Google Cloud Console에서 **웹 애플리케이션** 유형의 OAuth 클라이언트를 만듭니다.
2. **승인된 리디렉션 URI**에 `http://localhost:5173/api/v1/auth/google/callback`을 넣습니다. `.env`의 주소와 한 글자도 다르면 안 됩니다.
3. `backend/.env`에 적고 서버를 다시 켭니다.

   ```text
   GOOGLE_CLIENT_ID=받은 클라이언트 ID
   GOOGLE_CLIENT_SECRET=받은 비밀 값
   GOOGLE_CALLBACK_URL=http://localhost:5173/api/v1/auth/google/callback
   EMAIL_SENDER=console
   ```

4. `http://localhost:5173/login`에서 **Continue with Google**을 누릅니다. `127.0.0.1`로 열면 주소가 달라 실패합니다.

- Google 화면이 "테스트" 상태여도 등록하지 않은 사람이 로그인할 수 있습니다. 이름과 이메일만 요청하는 앱에는 Google이 이 제한을 적용하지 않습니다.
- 로컬, AWS 개발 서버, 운영은 클라이언트를 따로 만듭니다. AWS에서 연결하는 방법은 [infra/aws/README.md](../infra/aws/README.md#google-로그인)에 있습니다. AWS 개발 서버에서는 [허용한 계정](accounts/google_access.py)만 로그인합니다.
- `EMAIL_SENDER=console`이면 탈퇴 코드가 이메일로 가지 않고 **서버 터미널**에 나옵니다. `DJANGO_DEBUG=False`이면 동작하지 않습니다.
- 실제 이메일은 AWS 서버에서 `EMAIL_SENDER=ses`로 보냅니다. 비밀번호 대신 서버의 IAM 역할을 쓰고, `EMAIL_ALLOWED_RECIPIENTS`에 적은 주소에만 갑니다. [이메일](../infra/aws/README.md#이메일)을 봅니다.
- Gmail이나 Google Workspace 계정으로만 가입할 수 있습니다. 다른 회사의 이메일로 만든 Google 계정은 안내만 나오고 가입되지 않습니다.
- 이미 가입한 회원의 Google 이메일이 그런 주소로 바뀌면 로그인은 되지만 탈퇴 코드를 받을 수 없습니다.
- 가입하면 로컬 DB에 실제 이메일과 이름이 저장됩니다. 테스트용 계정을 씁니다.

## 관리자 로그인

관리자 계정과 OTP는 화면이 아니라 서버 명령으로 만듭니다. 기준은 `docs/policies/security.md` 2장에 있습니다.

### 처음 한 번만

관리자는 여러 명 만들 수 있습니다. 개발할 때는 각자 자기 컴퓨터에서 만들고, 계정 하나를 같이 쓰지 않습니다.

1. 휴대폰에 인증 앱(Google Authenticator 등)을 설치합니다.
2. 암호화 키를 만들어 `backend/.env`의 `OTP_ENCRYPTION_KEYS=` 뒤에 붙여 넣습니다. 이 키가 바뀌거나 없어지면 관리자가 모두 OTP를 다시 등록해야 합니다.

   ```powershell
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

3. 화면 공유, 녹화, `Start-Transcript`를 끄고 PowerShell 창에서 직접 실행합니다.

   ```powershell
   uv run python backend/manage.py create_admin
   ```

4. 이메일, 이름, 비밀번호를 적으면 QR과 키가 나옵니다. 둘 중 한 방법으로 등록합니다.
   - 인증 앱에서 **QR 코드 스캔**을 골라 QR을 찍습니다. QR이 잘려 보이면 창을 키우거나 글자를 작게 합니다.
   - 스캔할 수 없으면 **설정 키 입력**을 골라 키를 적습니다. 창이 좁으면 QR 없이 키만 나옵니다.
5. 앱에 나온 6자리를 입력합니다. 맞으면 화면이 지워지고 `관리자를 만들었습니다`가 나옵니다.

QR과 키는 다시 볼 수 없습니다. QR에도 같은 키가 들어 있으니 캡처하거나 다른 사람에게 보내지 않습니다. 명령이 화면을 지우지만 녹화나 따로 저장한 기록까지 지우지는 못합니다. 다른 사람이 봤을 수 있으면 바로 `reset_admin_otp`를 실행합니다.

### 관리자 웹 열기

`frontend/.env.development.local`에 `VITE_USE_MOCK=false`를 적고, Django 서버를 켠 뒤 `frontend` 폴더에서 `npm run dev:admin`을 실행합니다. 주소는 `http://localhost:5174`입니다. 로그인할 때는 등록할 때 쓴 번호가 아니라 **다음에 나온 번호**를 씁니다.

로그인, 회원 목록·검색·상세, 탈퇴 요청 조회, 콘텐츠와 FAQ의 등록·수정, 문의 답변을 쓸 수 있습니다. 콘텐츠는 Neo4j가 필요합니다. 삭제 시작과 다시 처리는 삭제·보관 기준이 승인되기 전이라 서버가 항상 거절합니다. 운영 현황에서는 활성 회원 계정과 미답변 문의의 현재 건수, 시드니 기준 오늘 가입과 연습 제출 건수를 확인할 수 있습니다.

### 관리자 명령

| 명령 (`uv run python backend/manage.py` 뒤에 적음) | 하는 일 |
|---|---|
| `create_admin` | 관리자를 만들고 OTP를 등록 |
| `reset_admin_otp` | 기존 OTP와 로그인을 모두 끊고 새로 등록. 휴대폰을 잃어버렸거나 OTP가 잠겼을 때 |
| `revoke_admin` | 관리자 권한을 해제하고 계정을 쓸 수 없게 함 |
| `changepassword 아이디` | 비밀번호 변경. 그 관리자의 로그인이 모두 끊김 |

Django 기본 관리자 페이지(`/admin/`)는 OTP를 거치지 않으므로 개발 환경에서도 열지 않습니다. `createsuperuser`로 만든 계정은 `reset_admin_otp`로 OTP를 등록해야 관리자 웹에 로그인할 수 있습니다.

## 아직 만들지 않은 회원·기록 기능

설계는 `docs/policies/`의 api.md 3~7장, database.md 5장·7장에 있습니다.

| 기능 | 언제 |
|---|---|
| 녹음 제출, 기록 상세, 다시 분석 API를 실제 회원에게 열기 | api.md 5장의 형식이 확정되면. 지금은 위의 개발용만 있음 |
| 녹음을 지운 뒤에도 같은 녹음인지 비교할 확인값 | 정식으로 열기 전. 녹음 보관 정책과 함께 정함 (DB 변경 필요) |
| 전사문 테이블 | 녹음·AI 평가 형식이 확정되면 |
| 분석 실행, 외부 AI 자동 재시도 1회(일시적인 장애만, 실행 180초 안에서) | 실행 도구와 모델이 확정되면. `start()`, `send()`, `save_result()`를 부름 |
| 오래 기다리거나 끝나지 않은 분석의 정기 정리 | 실행 도구가 확정되면. `fail_late()`를 부름 |
| 실제 S3에서 저장, 재생, 정리 확인 | AWS에 만든 뒤. 코드와 가짜 S3 테스트는 있음 |
| 녹음을 정해진 WAV로 바꾸기 | 녹음 화면에서. 서버는 바꾸지 않고 거절함 |
| 운영에서 녹음 자동 정리 | 운영에서 지우는 것이 승인되면. 공용 개발 서버는 15분마다 실행 |
| 실제 Google 계정 확인, 실제 이메일 발송 | Google 클라이언트와 AWS 계정이 준비되면. 코드와 AWS 파일은 있음 |
| 관리자 등록·복구용 화면(QR) | 납품 전에 검토 |
| 오래된 관리자 활동 기록 삭제 | 보관 기간이 승인되면. 그전에는 DB가 삭제를 막음 |
| 탈퇴한 회원의 데이터 삭제, 항목별 결과 테이블 | 삭제·보관 기준이 승인되면. 삭제를 시작할 때 탈퇴 요청 줄을 잠그고 상태를 다시 확인 |
| 파일럿 제안인 평가 비중·횟수·시간의 확정 | 샘플 녹음으로 확인하면. `practice/rubric.py` |
| 잔디 시작일과 주 경계 | 기준이 확정되면 |

## 운영 설정

코드는 하나이고, 개발과 운영은 **환경변수의 값**으로 나눕니다. `DJANGO_DEBUG=True`일 때만 개발이고, 없거나 다른 값이면 운영입니다. 운영 값은 `backend/.env`에 적지 않고 서버의 환경변수로 넣습니다.

| 환경변수 | 개발 (`.env.example` 그대로) | 운영 |
|---|---|---|
| `ALLOWED_HOSTS` | 내 컴퓨터의 주소만 받음 | **회원 사이트**의 실제 주소를 적음. 두 값을 모두 비우면 모든 요청을 400으로 거절. `*`이나 `.example.com`을 적으면 서버가 켜지지 않음 |
| `APP_ENV` | 비움 | `production`. 공용 개발 서버는 `dev`. 없거나 틀리면 실제 이메일과 Google 로그인이 막힘 |
| `GOOGLE_ALLOWED_ACCOUNTS` | 비움. 제한하지 않음 | 비움. 공용 개발 서버에서만 적고, 비우면 아무도 Google로 로그인하지 못함 |
| `ADMIN_HOSTS` | 비움. 주소를 나누지 않음 | **관리자 사이트**의 실제 주소를 적음. 필수. `ALLOWED_HOSTS`와 겹치면 안 됨. `*` 규칙은 같음 |
| `TRUST_PROTO_HEADER` | 헤더를 믿지 않음 | 앞단 서버가 `X-Forwarded-Proto`를 항상 새로 덮어쓸 때만 `True` |
| `HSTS_SECONDS` | 항상 0 | 적지 않으면 3600. 문제가 없으면 늘림 |
| `RECORDING_STORAGE`, `RECORDING_BUCKET` | `local`이나 비움 | `s3`와 버킷 이름. `s3`인데 버킷이 없으면 서버가 켜지지 않음. 운영용 버킷은 아직 만들지 않음 |
| `POSTGRES_SSLROOTCERT` | 비움. 기존처럼 연결 | DB 인증서를 확인할 파일의 경로. 운영은 항상 `verify-full`로 연결하므로 비우면 DB에 연결하지 않음 |

아래 값도 운영에서는 모두 필요합니다: `DJANGO_SECRET_KEY`(맨 위 `.env` 만들기의 명령으로 새로 만든 값), `POSTGRES_`로 시작하는 접속 정보, `TRUSTED_PROXY_COUNT`(프록시가 없으면 `0`), `OTP_ENCRYPTION_KEYS`, `GOOGLE_`로 시작하는 세 값(`GOOGLE_CALLBACK_URL`은 `ALLOWED_HOSTS`에 적은 회원 도메인), `EMAIL_SENDER=ses`, `EMAIL_FROM`, `EMAIL_ALLOWED_RECIPIENTS`(모든 회원에게 보내려면 `*`. 개발 서버에서는 동작하지 않음)

운영에서는 HTTP로 온 요청을 HTTPS로 옮깁니다. 앞단 서버가 HTTPS를 풀어 http로 넘기는데 `TRUST_PROTO_HEADER`가 없으면 같은 주소로 끝없이 옮겨집니다.

AWS에 배포할 때 확인할 것입니다. 공용 개발 서버는 로드밸런서 없이 만들므로 [infra/aws/README.md](../infra/aws/README.md)를 따르고, 아래의 로드밸런서 항목은 로드밸런서를 쓸 때만 봅니다.

- CloudFront의 캐시와 쿠키 전달은 [security.md](../docs/policies/security.md) 8장의 기준으로 설정합니다. 로드밸런서까지 http로 연결하면 `X-Forwarded-Proto`가 `http`가 되어 끝없이 옮겨집니다.
- 로드밸런서의 인증서에는 CloudFront에 원본으로 적은 주소나 CloudFront가 넘기는 `Host`(실제 서비스 주소)가 들어 있어야 합니다. 아니면 CloudFront가 502로 답합니다.
- 로드밸런서의 상태 확인 주소는 `/healthz`로, 성공 코드는 `200`으로 정합니다. `/api/health/`는 서버의 내부 IP로 물어보면 400이라 쓸 수 없습니다. `/healthz`는 DB를 확인하지 않으므로 DB 장애는 RDS의 알림으로 따로 확인합니다.
- RDS의 인증서 파일은 AWS가 주는 [global-bundle.pem](https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem)을 씁니다. 비밀 파일이 아닙니다. `POSTGRES_HOST`에는 RDS가 준 주소를 그대로 적습니다. 따로 만든 주소나 IP를 적으면 인증서와 맞지 않아 거절됩니다.
- RDS Proxy를 쓰면 인증서가 다릅니다. 위 파일 대신 서버에 설치된 공용 인증서 파일의 경로를 적습니다.
- 운영 서버에는 `uv sync --locked --no-dev`로 설치합니다. 교재 PDF 추출에 쓰는 개발용 패키지가 빠집니다.
- 운영과 같은 값을 넣고 `uv run --no-dev python backend/manage.py check --deploy`를 실행합니다. 필요한 값이 빠지거나 틀리면 `accounts.E001`~`E003`이 나오고 명령이 실패하므로, 배포 과정에 넣어 두면 배포가 멈춥니다.

### 회원·관리자 주소 나누기

운영과 AWS 개발 서버에서는 [config/sites.py](config/sites.py)가 요청이 온 주소를 보고 API를 나눕니다. CloudFront도 같은 규칙으로 막지만, 그 설정이 틀리거나 빠지면 회원 주소에서 관리자 로그인이 열리므로 Django에서 한 번 더 막습니다.

| API | 회원 주소 | 관리자 주소 |
|---|---|---|
| `/api/v1/admin/...` | 404 | 됨 |
| `/api/v1/auth/csrf` | 됨 | 됨. 관리자 로그인에 필요함 |
| 나머지 `/api/...` | 됨 | 404 |

- 막힌 요청에는 없는 주소와 똑같은 404 `NOT_FOUND`로 답합니다. 세션과 DB를 읽지 않으므로 로그인 실패 횟수와 관리자 활동 기록에도 남지 않습니다.
- 주소만 봅니다. 로그인, OTP, 세션, CSRF는 그 뒤에서 그대로 확인합니다.
- `X-Forwarded-Host`처럼 방문자가 지어낼 수 있는 헤더는 보지 않습니다.
- 로컬에서는 `ADMIN_HOSTS`를 비워 두므로 한 주소에서 모두 쓸 수 있습니다. 로컬에서 나누기를 시험하려면 `ALLOWED_HOSTS=localhost`와 `ADMIN_HOSTS=admin.localhost`처럼 둘 다 적습니다.
- `check --deploy`는 `ALLOWED_HOSTS`나 `ADMIN_HOSTS`가 없거나, 실제 도메인이 아닌 값이 있거나, 서로 겹치면 `accounts.E004`로 실패합니다. 두 값의 규칙은 같습니다. 검사를 건너뛰고 서버를 켜도 겹친 주소에서는 관리자 API가 열리지 않습니다.
- 주소만 보려면 `check --deploy --tag sites`를 실행합니다. Google이나 이메일 값이 없어도 됩니다.

## 테스트

```powershell
uv run python backend/manage.py test backend
```

임시 DB(`test_pilates_dev`)를 만들어 쓰고 지웁니다. 개발 DB의 데이터는 바뀌지 않습니다.

## 승인 교재 시험 적재

`ingest_textbook_pilot`은 `data/<course>/ab/pilot-b-chunks.json`의 동작 한 개를 시험 적재합니다. 아래 예시는
합성 자료용입니다. 운영 교재의 본문과 결과 JSON은 로컬 `data/`에 보관합니다.

```powershell
uv run --locked python backend/manage.py ingest_textbook_pilot --course mat --motion-id synthetic-pilot --title "Synthetic notes" --edition "Demo" --alias "sample movement" --topic "7=setup" --topic "8=check"
```

1. 실제로 적용하기 전에 교재명·판본과 동작 ID를 확인하고, 인쇄 쪽수마다 해당 쪽의 검색 주제를 `--topic "쪽수=검색어"`로 지정합니다. 동작명이나 별칭은 `--alias`로 추가합니다.
2. 관리자 콘텐츠 화면에서 해당 동작 ID와 기구를 등록한 뒤, 검증했던 명령에 `--apply`를 붙입니다. 로컬 Bolt Neo4j와 로컬 Ollama의 `bge-m3:latest`가 필요합니다. 적재 시 1024차원 임베딩을 함께 저장합니다.
3. 같은 명령을 다시 실행했을 때 `new_nodes=0, new_relationships=0`인지 확인합니다. 같은 교재·판본·동작에서 본문이 바뀐 입력은 저장을 거절합니다.
4. 관리자 화면에서 회원 공개와 교재 출처를 설정한 뒤 회원 상세를 원본과 대조합니다.

## 교재 전체 적재

`ingest_textbook_bulk`는 매트·리포머 교재의 모든 동작을 찾아 로컬 Neo4j에 한 번에 넣습니다. 교재 PDF와 추출 JSON은 `data/`에만 두고 GitHub에 올리지 않습니다.

1. 추출 파일이 없으면 만듭니다. `data/mat/mat_full_pages.json`과 `data/reformer/reformer_pages.json`이 생깁니다.

   ```powershell
   uv run --locked python backend/contents/extract_reformer_pages.py --course mat
   uv run --locked python backend/contents/extract_reformer_pages.py --course reformer
   ```

2. 먼저 확인만 합니다. Neo4j에 쓰지 않고 동작·쪽·청크 수와 ID 충돌을 보여 줍니다.

   ```powershell
   uv run --locked python backend/manage.py ingest_textbook_bulk
   ```

3. 로컬 Ollama(`bge-m3:latest`)를 켜고 적재합니다. `--publish`를 붙이면 동작을 회원에게 공개합니다.

   ```powershell
   uv run --locked python backend/manage.py ingest_textbook_bulk --apply --publish
   ```

4. 같은 명령을 다시 실행하면 `embedded=0, new_nodes=0, new_relationships=0`이 나와야 합니다.

- 동작 ID는 팀이 승인한 번호를 씁니다. 매트는 교재 순서대로 `mat-001`~`mat-066`, 리포머는 Footwork Parallel Heels가 `reformer-001`이고 나머지는 교재 순서대로 `reformer-002`~`reformer-059`입니다. 동작 수가 66개, 59개와 다르면 쓰지 않고 멈춥니다. 교재 순서가 바뀌어도 확정된 ID는 바꾸지 않아야 하므로 새 판본을 넣기 전에 ID를 먼저 확인합니다. ID를 바꿔 다시 적재하면 예전 ID의 동작은 비공개로 바뀌고, 그 동작에 넣은 영상과 큐잉은 새 ID로 옮겨지지 않습니다.
- 이미 등록된 동작의 영상, 큐잉, 이름은 바꾸지 않고 비어 있는 값만 채웁니다. 같은 ID가 다른 동작이면 아무것도 쓰지 않고 멈춥니다.
- 한 쪽 안에서 400자씩, 80자를 겹쳐 나누고 청크마다 동작 이름과 소제목 검색어를 붙입니다. 사진 설명과 편집 메모는 뺍니다.
- 교재가 바뀌면 추출부터 다시 합니다. 본문이 달라진 청크만 다시 임베딩하고, 없어진 청크는 이 명령이 만든 것만 지웁니다.
- Ask AI는 이 데이터를 쓰지 않습니다. 아래 [회원 Ask AI 검색과 답변](#회원-ask-ai-검색과-답변)의 PostgreSQL 자료를 씁니다.

## 콘텐츠 상세 교재 출처

Neo4j를 쓰는 경우 관리자 웹 **콘텐츠**에서 교재명·판본·시작 쪽수·끝 쪽수를 입력하고 **공개 동작 상세에 교재 출처 표시**를 선택합니다. 출처 공개는 기본적으로 꺼져 있습니다. 회원 상세에서는 동작과 출처가 모두 공개된 경우에만 출처를 표시합니다. 쪽수는 1 이상의 정수이며 같은 쪽을 시작·끝에 넣으면 한 쪽으로 표시합니다.

로컬 테스트용 콘텐츠에는 합성 교재명과 판본을 입력하고 시작·끝 쪽수를 같은 값으로 저장합니다. 회원 상세에서 한 쪽으로 표시되는지 확인한 뒤, 끝 쪽수를 늘려 범위 표시를 확인합니다. 출처 공개를 끄면 상세에서 출처가 사라집니다. 영상 공개 여부는 별도로 적용됩니다.

### Neo4j 없이 로컬 합성 출처 확인

로컬 Django에서 `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`를 모두 비우고 `DJANGO_DEBUG=True`와 `CONTENT_DEMO_SOURCE=True`를 설정한 뒤 서버를 시작하면, `reformer-001` 상세에 합성 교재명·판본·쪽수가 표시됩니다. 기본 설정에서는 출처가 생략되며 상세와 연습 진입은 그대로 사용할 수 있습니다. 합성 출처는 실제 교재의 서지 정보를 나타내지 않습니다.

## 로컬 리포머 교재 검색

1. 팀에서 공유한 리포머 최종 PDF를 저장소 루트의 `data/reformer/`에 둡니다. 같은 폴더에 PDF를 여러 개 두었다면 추출 명령에 `--pdf "파일명.pdf"`를 붙여 사용할 파일을 지정합니다.
2. 프로젝트 루트에서 아래 명령을 실행합니다. PDF를 읽는 `pdfplumber`는 개발용 패키지라 `--no-dev`를 붙이면 설치되지 않습니다.

   ```powershell
   uv sync --locked
   uv run --locked python backend/contents/extract_reformer_pages.py
   uv run --locked python backend/contents/chunk_reformer_sections.py
   ```

   출력 파일은 `data/reformer/reformer_pages.json`, `data/reformer/reformer_section_chunks.json`입니다. 교재가 바뀌면 추출과 청킹을 순서대로 다시 실행합니다.

3. 교재에 있는 동작과 소제목으로 질문을 바꿔 실행합니다.

   ```powershell
   uv run python -c "import sys; sys.path.insert(0, 'backend/contents'); from reformer_search import search_reformer; print(search_reformer('footwork starting position'))"
   ```

4. 해당 교재 문단과 출처가 나오는지 확인합니다. 범위 밖 질문에는 근거 없음 안내가 나옵니다.

회원 화면의 챗봇(**Ask AI**)은 이 검색을 쓰지 않습니다. 아래 [회원 Ask AI 검색과 답변](#회원-ask-ai-검색과-답변)을 따릅니다.

PDF와 JSON은 `data/`에 보관하고 Git 커밋과 공개 이슈·PR에서는 제외합니다. 테스트를 공유할 때는 직접 작성한 샘플 문장을 사용합니다.

`http://localhost:5173/api/health/`는 Django의 응답과 CSRF 쿠키를 확인하는 데 사용합니다. DB 연결은 `migrate`와 테스트로 확인합니다.

## 챗봇 테스트 API

`POST /api/chat/`는 Django 개발 서버에서 로컬 리포머 검색 데이터를 읽습니다. 질문의 동작명과 소제목 키워드에 맞는 문단과 출처를 반환합니다. 질문은 공백을 제외한 내용이 있어야 하고 전체 길이는 100자 이하여야 합니다. CSRF 토큰이 필요합니다. 지금 회원 화면은 이 주소를 부르지 않습니다.

| 상태 | 응답 |
| --- | --- |
| 200, 근거 있음 | `answer`와 교재명·동작명·소제목·페이지를 담은 `sources` |
| 200, 근거 없음 | 안내 문구를 담은 `answer`, 빈 `sources` |
| 400, 요청 오류 | `error` |
| 503, 검색 데이터 사용 불가 | `error`. 추출과 청킹을 다시 실행한 뒤 확인합니다. |

`DJANGO_DEBUG=True`에서만 열리며, 운영 환경에서는 404입니다. 현재 범위는 로컬 키워드 검색과 출처 표시입니다.

## 회원 Ask AI 검색과 답변

`POST /api/v1/chat`은 로그인과 필수 약관 동의가 끝난 회원이 사용합니다. 교재는 PostgreSQL(pgvector)에 저장하고, 회원이 고른 교재(매트 또는 리포머) 안에서만 찾습니다. 요청과 응답은 [api.md](../docs/policies/api.md)에 있습니다.

```text
질문 → 질문 바꾸기(OpenAI) → 동작 이름 찾기 또는 벡터+키워드 검색 → 동작 전체 글로 답변(OpenAI)
```

### 준비

1. DB 이미지가 `pgvector/pgvector:pg16`으로 바뀌었습니다. 저장된 데이터는 그대로 두고 컨테이너만 다시 만든 뒤 마이그레이션합니다.

   ```powershell
   docker compose -f backend/docker-compose.yml up -d
   uv sync --locked
   uv run --locked python backend/manage.py migrate
   ```

2. 교재 PDF를 `data/`에 두고 먼저 확인만 합니다. 매트는 동작 66개, 리포머는 59개가 나와야 합니다.

   ```powershell
   uv run --locked python backend/manage.py load_manuals --mat "data/mat/파일.pdf" --reformer "data/reformer/파일.pdf"
   ```

3. Ollama(`bge-m3:latest`)와 Neo4j를 켜고 아래의 [교재 판본 저장과 전환](#교재-판본-저장과-전환) 순서로 저장합니다. `load_manuals`는 확인만 하고 저장하지 않습니다.
4. `backend/.env`에 `MEMBER_CHAT_RETRIEVAL=True`와 `OPENAI_API_KEY`를 적고 Django를 다시 켭니다. 기본 모델은 `gpt-6-luna`이며 `OPENAI_CHAT_MODEL`로 바꿀 수 있습니다. 키는 GitHub, 채팅, 화면 캡처에 남기지 않습니다.

### 저장하기 전에 바뀐 것 확인

`compare_manuals`는 새 교재를 승인된 동작 ID, 이미 저장된 교재와 비교합니다. 어떤 DB에도 쓰지 않고 Ollama와 OpenAI도 부르지 않습니다.

```powershell
uv run --locked python backend/manage.py compare_manuals --mat "data/mat/파일.pdf" --reformer "data/reformer/파일.pdf" --ids "data/motion_ids.csv"
```

- `--ids`는 승인된 동작 ID 기준표입니다. 엑셀에서 **CSV UTF-8(쉼표로 분리)** 로 저장하고 `data/`에만 둡니다.
- DB 없이 기준표와만 비교하려면 `--no-db`를 붙입니다. 이때는 내용 비교와 동작 교체 확인을 하지 않습니다.

| 기준표의 칸 | 내용 |
|---|---|
| `동작 ID`, `동작명 (교재 표기)`, `교재 장`, `인쇄 쪽수` | 필수. 공통 안내는 `mat-guide-1`처럼 적고 제목을 이름으로 씀 |
| `참조 번호` | 매트 본문이 이 동작을 가리키는 번호(`F18`). 칸이 없으면 처음 승인한 교재의 번호를 사용 |
| `이전 이름` | 같은 동작의 이름만 바뀌었을 때, 저장된 이름 |
| `확인한 교재` | 내용이 크게 바뀌었지만 같은 동작일 때, 그 교재 PDF의 sha256 앞 12자리. 다른 파일에는 통하지 않음 |
| `상태` | 교재에서 빠진 동작은 줄을 지우지 않고 `사용 중지`. 그 번호는 다시 쓰지 않음 |

| 표시 | 뜻 | 할 일 |
|---|---|---|
| `[변경]`, `[연결]` | 같은 동작에서 바뀐 것, Regression 같은 연결이 가리키는 동작이 바뀐 것 | 교재와 맞는지 확인 |
| `[신규 후보]` | 기준표에 없는 동작. ID를 자동으로 매기지 않음 | 새 동작이면 쓰지 않은 번호로 줄을 추가 |
| `[삭제 후보]` | 새 교재에 없는 동작 | 교재 담당자에게 확인하고 `상태`에 `사용 중지` |
| `[이름 변경 후보]` | 이름은 다르지만 내용이 거의 같음 | 같은 동작이면 기준표의 이름을 고치고 `이전 이름`을 적음 |
| `[교체 후보]` | 자리나 이름은 비슷하지만 내용이 다름 | 다른 동작이면 예전 번호는 `사용 중지`, 새 동작은 새 번호 |
| `[이름 변경·교체 확인]` | 저장된 내용이 없어 둘을 구분할 수 없음 | 교재를 보고 위의 둘 중 하나로 처리 |
| `[충돌]` | 번호가 다른 동작에 다시 쓰임, 참조가 엉뚱한 동작을 가리킴, 읽지 않은 쪽이 있음, 목차와 다름 | 기준표나 교재를 바로잡은 뒤 다시 실행 |
| `[승인 대기 표시]`, `[검토 중인 문구]` | 교재에 남아 있는 표시의 쪽수와 동작 ID | 회원에게 공개하거나 외부 AI에 보내기 전에 확인 |

사람이 정할 것이 남으면 명령이 오류로 끝납니다. 소제목 같은 구조가 다르거나 예전 스프링 예시가 있는 교재는 비교하지 않고 멈춥니다.

### 교재 판본 저장과 전환

`manual_revision`은 교재를 한 번 읽어 PostgreSQL(교재 글, 검색, 임베딩)과 Neo4j(챕터, 순서, 쪽수)에 함께 준비하고, 두 DB가 맞는지 확인한 뒤 전환합니다. 준비하는 동안에는 지금 쓰는 교재가 그대로 보입니다. Neo4j와 Ollama를 켜고 실행합니다.

```powershell
uv run --locked python backend/manage.py manual_revision register mat "data/mat/파일.pdf" --ids "data/motion_ids.csv" --edition "교재에 적힌 판본 이름"
uv run --locked python backend/manage.py manual_revision list
uv run --locked python backend/manage.py manual_revision prepare 1
uv run --locked python backend/manage.py manual_revision activate 1
```

끝의 `1`은 `register`와 `list`가 알려 주는 판본 번호입니다.

| 명령 | 하는 일 |
|---|---|
| `register` | `compare_manuals`와 같은 확인을 통과한 교재만 초안으로 저장. 같은 교재는 다시 만들지 않음 |
| `prepare` | 필요한 글만 임베딩하고 Neo4j에 챕터와 순서를 저장한 뒤 두 DB를 대조 |
| `activate` | 준비한 판본으로 전환. 바뀐 동작만 저장 |
| `approve member`, `approve external-ai` | 기관이 승인한 사실을 따로 기록. 취소는 `--cancel` |
| `reembed` | 임베딩 모델이 바뀌었을 때 사용 중인 판본을 다시 임베딩. 다 만든 뒤 한 번에 바꿈 |
| `stop` | 준비를 그만둠 |

- **실패하거나 중간에 꺼지면 같은 명령을 다시 실행합니다.** 만들어 둔 임베딩은 다시 쓰고, 지금 쓰는 교재는 바뀌지 않습니다. 같은 교재의 작업은 한 번에 하나만 실행됩니다.
- **이전 판본으로 되돌리기**: `list`에서 `retired` 판본의 번호를 찾아 `prepare`, `activate`를 차례로 실행합니다. 임베딩을 보관하고 있어 새로 만들지 않습니다.
- **챗봇은 찾은 교재 글을 OpenAI로 보냅니다.** 그래서 `approve external-ai`를 기록한 판본만 챗봇 검색에 들어갑니다. 승인을 취소하면 바로 빠지고, 그 교재의 질문에는 503으로 답합니다. 이미 챗봇이 쓰는 교재가 있으면 승인 전 판본으로는 전환하지 않습니다. 교재를 챗봇에서 빼려는 것이면 `--remove-from-chat`을 붙입니다. 회원 공개를 승인한 판본은 이때도 회원 공개 승인 전 판본으로 바꾸지 않습니다.
- `approve member`는 기록만 합니다. 회원 화면에 교재 글을 보여 주는 기능을 만들 때 이 값을 확인해야 합니다.
- Neo4j의 동작 이름, 영상, 큐잉, 공개 상태는 바꾸지 않습니다. 새 동작은 비공개로 추가합니다. 처음 연결할 때 이름이 교재와 다르면 멈추며, 관리자가 이름만 바꾼 같은 동작이면 `prepare 1 --same-motion mat-003`처럼 적습니다.
- 교재를 저장하는 길은 이 명령 하나입니다. `load_manuals --apply`는 판본 확인과 승인을 거치지 않아 막았습니다. 예전에 그렇게 저장한 교재는 그대로 남고, `list`에 `[확인]`으로 표시됩니다.
- 임베딩 모델의 파일이 바뀌면 글이 같아도 다시 임베딩합니다. 준비하는 도중에 바뀌면 그때 만들던 글은 저장하지 않고 멈춥니다. 준비한 뒤에 바뀌면 전환하지 않습니다.
- 챗봇은 질문을 지금 켜진 모델로 임베딩합니다. **Ollama에서 모델을 새로 받았으면 `list`를 실행하고, `[확인]`이 나온 판본에 `reembed`를 실행합니다.** 챗봇이 이 차이를 스스로 확인하는 기능은 아직 없습니다.

Neo4j 쿼리 테스트는 빈 시험용 Neo4j가 있을 때만 실행됩니다. `NEO4J_TEST_URI`와 `NEO4J_TEST_PASSWORD`를 정하고 `manage.py test contents.test_manual_load`를 실행합니다.

### 청킹 전략 비교

| `CHUNK_STRATEGY` | 검색에 쓰는 글 |
|---|---|
| `A` | 동작 전체 |
| `B` (기본) | 동작 전체 + 안전·교정 카드 |
| `C` | 동작 부분 / 티칭 부분 |

어떤 전략이든 찾은 동작을 최대 8개까지, 동작 전체로 답변 모델에 보냅니다. 세 전략의 글은 한 번에 저장되므로 바꿀 때 다시 적재하지 않습니다. 아래 명령은 정답 동작이 상위 1, 3, 5개 안에 든 질문 수를 셉니다. 질문 파일은 `data/`에 두고 저장소에 올리지 않습니다.

```powershell
uv run --locked python backend/manage.py compare_chunking data/chat_questions.json
```

`--rewrite`를 붙이면 실제 챗봇처럼 OpenAI로 질문을 바꾼 뒤 검색합니다. 요금이 발생합니다.

### 알아 둘 점

- 말투와 답변 규칙은 `contents/chat_prompts.py`에 있습니다. 교재 문장을 읽어 주지 않고 대화하듯 풀어서 답하되, 내용은 검색한 교재에 있는 것만 씁니다.
- 이름이 맞는 동작이 여러 개면 고르게 하고, 필라테스와 상관없는 질문과 통증, 부상, 질병 질문에는 답하지 않습니다. 목록 질문은 AI를 거치지 않고 조건에 맞는 동작을 모두 보여 줍니다.
- 출처와 동작 링크는 서버가 붙입니다. AI가 적은 출처나 저장되지 않은 동작 ID는 쓰지 않습니다.
- Ollama에 연결하지 못하면 키워드로만 찾고 경고 로그를 남깁니다. OpenAI에 연결하지 못하거나 교재를 넣지 않았으면 `503 TEMPORARILY_UNAVAILABLE`입니다.
- OpenAI에는 질문, 화면이 보낸 최근 문답 3개, 검색한 교재 내용만 보내고 회원 정보는 보내지 않습니다. 서버는 대화를 저장하지 않습니다. 호출마다 모델, 토큰 수, 걸린 시간이 `Chat usage` 로그에 남습니다.
- 관리자 화면의 공개 설정은 Ask AI에 적용되지 않습니다. 동작을 비공개로 바꿔도 Ask AI의 교재 자료에서는 빠지지 않습니다.
- 스프링 예시가 두 가지씩 있는 예전 리포머 교재는 적재하지 않고 멈춥니다.
- 마이그레이션 계정은 pgvector 확장을 만들 수 없습니다. AWS 개발 DB에서는 `up-setup-db`가 먼저 만들고, 다른 배포 DB에서는 마이그레이션 전에 DB 관리자 계정으로 `CREATE EXTENSION IF NOT EXISTS vector;`를 한 번 실행합니다.

## 로컬 Neo4j 합성 데이터 적재 검증

로컬 Neo4j를 실행한 뒤 프로젝트 루트에서 아래 명령을 실행합니다.

```powershell
uv run --locked python backend/contents/neo4j_ingestion.py
```

스크립트는 `bolt://127.0.0.1:7687`에 접속합니다. 비밀번호는 실행 중에 입력하며 화면에 표시되지 않습니다.

같은 합성 데이터를 두 번 적재합니다. 두 번째 적재에서 새 노드와 관계가 각각 0개이고, `demo-motion-76`의 청크·교재명·쪽수가 조회되면 `검증 통과`가 표시됩니다.

## 로컬 Neo4j 합성 데이터 벡터 검색 검증

로컬 Ollama에 `bge-m3:latest` 모델이 있고 Neo4j가 실행 중일 때, 프로젝트 루트에서 아래 명령을 실행합니다.

```powershell
uv run --locked python -m backend.contents.neo4j_vector_search
```

실행 중 입력하는 비밀번호는 로컬 Neo4j 접속에 사용합니다. 합성 청크 두 건과 질문을 1024차원으로 임베딩하고, 합성 검증용 벡터 인덱스에서 동작 ID·교재명·쪽수를 조회합니다. 관련 청크가 1위이고 두 결과의 출처가 일치하면 `검증 통과`가 표시됩니다.

### 관리자 콘텐츠 등록·수정

로컬 Neo4j를 실행하고 `backend/.env`에 `NEO4J_URI`, `NEO4J_USER`,
`NEO4J_PASSWORD`, `NEO4J_DATABASE`를 설정합니다. 처음 연결할 때 고유 동작 ID
제약을 준비합니다.

```powershell
uv run --locked python backend/manage.py prepare_content_catalog
```

관리자 웹의 **콘텐츠**에서 교재명·판본, 동작 ID·이름·기구, 큐잉 문구와 영상 URL을
등록하고 수정할 수 있습니다. 등록 시 같은 ID의 기존 Neo4j 동작 노드가 있으면 그
노드에 관리 정보를 추가합니다. 등록한 ID는 수정 시 유지합니다. 기존 콘텐츠와 신규
콘텐츠는 기본으로 비공개입니다. **회원 목록과 검색에 공개**를 선택해 저장한 동작만
회원 목록·검색·상세에 표시됩니다.

영상은 승인된 자료의 직접 재생 URL을 입력하고 **공개 동작에 영상·자막·스크립트 표시**를
선택해 저장합니다. 기존 영상은 기본으로 비공개입니다. 영어 자막에는 WebVTT 파일 URL,
영어 스크립트에는 표시할 본문을 입력합니다. 다른 출처의 영상과 자막을 함께 재생하려면
영상·자막 서버 양쪽이 회원 웹의 출처를 CORS로 허용해야 합니다. HTTPS에서 공개할 때는
두 파일 모두 HTTPS 주소를 사용합니다.

## 로컬 Mat PDF 청킹과 쪽수 검증

합성 PDF를 임시로 생성하는 테스트입니다. 실제 Mat 교재나 데이터 폴더 없이 실행할 수 있습니다.

```sh
uv run --locked python -m unittest backend.contents.test_mat_chunking
```

권한과 최종 판본이 확인된 교재를 처리할 때는 PDF 뷰어에서 1부터 세는 쪽을 JSON 키로 지정합니다. 아래 값은 테스트 예시입니다. 한 쪽에 여러 동작이 있으면 동작별 구간을 확인한 뒤 적용 방식을 정합니다.

```json
{
  "2": {"motion_id": "mat-demo-001", "motion_name": "Demo Mat Movement", "printed_page": 11}
}
```

```sh
uv run --locked python -m backend.contents.chunk_mat_pages --pdf data/mat/demo.pdf --page-map data/mat/demo-map.json --title "Synthetic Mat Manual" --edition "Demo v1" --output data/mat/demo-chunks.json
```

지정한 PDF 쪽만 청킹하고, 인쇄 쪽수는 해당 페이지 하단에서 확인합니다. JSON에는 PDF·인쇄 쪽수, 동작 ID·이름, 교재명·판본과 원본 해시를 저장합니다. 쪽수 불일치, 없는 페이지, 중복 매핑 키, 같은 동작 ID의 이름 충돌은 오류로 처리합니다. 실제 원본과 추출 결과는 승인된 내부 위치에 보관합니다.
