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

## 서버 실행

```powershell
uv run python backend/manage.py runserver 127.0.0.1:8000
```

dev를 새로 받았을 때는 먼저 `uv sync`와 `migrate`를 실행합니다.

## 테스트

```powershell
uv run python backend/manage.py test accounts
```

임시 DB(`test_pilates_dev`)를 만들어 쓰고 지웁니다. 개발 DB의 데이터는 바뀌지 않습니다.

## 화면 연동 확인

1. Django를 켜둔 상태로 별도 터미널에서 `frontend` 폴더로 이동해 `npm run dev`를 실행합니다.
2. `http://localhost:5173/api/health/`에서 `{"status":"ok"}`를 확인합니다.
3. `http://localhost:5173/`에서 **Ask AI**를 열고 질문을 보냅니다. `This is a test reply from Django.`가 표시되면 연결이 정상입니다.

`/api/health/`는 DB를 쓰지 않습니다. DB 연결은 `migrate`와 테스트로 확인합니다.

## 챗봇 테스트 API

`POST /api/chat/`

요청 예시
```json
{"question": "What is Pilates?"}
```

응답 예시
```json
{"answer": "This is a test reply from Django.", "sources": []}
```

React는 Django의 CSRF 토큰을 받아 전송합니다. 현재 API는 DB 없이 예시 답변을 반환합니다. 실제 교재 검색과 출처 표시는 자료 확인 후 연동합니다.

개발 환경(`DJANGO_DEBUG=True`)에서만 열립니다. 운영에서는 404입니다.

## Django 기본 관리자 페이지

`http://127.0.0.1:8000/admin/`은 개발 환경(`DJANGO_DEBUG=True`)에서만 열립니다. 운영에서는 404입니다. 실제 관리자 웹이 아니며, 관리자 로그인과 OTP는 아직 만들지 않았습니다.
