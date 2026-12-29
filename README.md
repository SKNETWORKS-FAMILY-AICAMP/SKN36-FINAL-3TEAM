# United Pilates AI

필라테스 지도자 과정의 교육생과 강사가 영어 큐잉(동작을 말로 설명하는 것)을 연습하도록 돕는 반응형 웹 서비스입니다.

교재 내용을 묻고, 동작을 찾아보고, 직접 설명을 녹음해 피드백을 받는 과정을 한곳에 모으는 것이 목표입니다. 화면은 영어, 한국어, 중국어를 지원합니다.

> 개발 중인 프로젝트입니다. 녹음 화면과 AI 평가는 아직 없고, AWS에도 배포하지 않았습니다.

## 주요 기능

| 기능 | 내용 | 상태 |
|---|---|---|
| 회원 | 로그인, 약관 동의, 언어 설정, 탈퇴 요청과 취소 | 구현 |
| 마이페이지 | 연습 기록, 점수, 연습한 날 | 구현 |
| 동작 콘텐츠 | 목록, 검색, 상세, 영상 | 구현 (Neo4j 필요) |
| 도움말 | 자주 묻는 질문, 1:1 문의 | 구현 |
| 관리자 | 회원 조회, 콘텐츠·FAQ 관리, 문의 답변, 운영 현황 | 구현 |
| Google 로그인, 이메일 발송 | 가입, 본인 확인 코드 | 코드 작성, 실제 서비스 연결은 미검증 |
| 교재 챗봇 | 교재를 근거로 답변 | 로컬 개발용 |
| 큐잉 연습 | 녹음, 음성 인식, AI 평가, 피드백 화면 | 개발 예정 |

탈퇴는 요청과 취소까지만 되고 실제 삭제는 되지 않습니다. 자세한 범위는 [기능별 구현 상태](docs/handover/features.md)에 있습니다.

## 기술 스택

| 구분 | 기술 |
|---|---|
| 프론트엔드 | React 19, TypeScript, Vite, React Router, react-i18next |
| 백엔드 | Python 3.13, Django 5.2, Django REST Framework |
| 데이터베이스 | PostgreSQL 16, Neo4j 5 |
| 챗봇(로컬) | Ollama |
| 테스트·CI | Django test, Vitest, Oxlint, GitHub Actions |
| 인프라(준비 중) | AWS CloudFormation |

## 시스템 아키텍처

```mermaid
flowchart LR
  M[회원 웹<br/>React] --> D[API 서버<br/>Django]
  A[관리자 웹<br/>React] --> D
  D --> P[(PostgreSQL<br/>회원, 연습 기록)]
  D --> N[(Neo4j<br/>교재, 동작 콘텐츠)]
  D -.-> G[Google 로그인, 이메일]
  D -.-> R[녹음 저장소<br/>S3]
  D -.-> S[음성 인식, AI 평가]
```

점선은 아직 실제 서비스에 연결하지 않은 부분입니다. 구성한 이유는 [시스템 아키텍처](docs/handover/architecture.md)에 있습니다.

## 폴더 구조

```text
├─ frontend/
│  ├─ src/            회원 웹
│  └─ admin/          관리자 웹
├─ backend/
│  ├─ config/         프로젝트 설정, 공통 API 처리
│  ├─ accounts/       회원, 동의, 탈퇴, 관리자
│  ├─ practice/       연습 기록, 녹음, 평가 결과
│  ├─ contents/       동작 콘텐츠, 챗봇, FAQ
│  └─ inquiries/      1:1 문의
├─ infra/aws/         AWS 구성 파일과 배포 스크립트
├─ docs/              정책, 설계, 인수인계 문서
└─ .github/workflows/ 자동 검사
```

## 로컬 실행

명령은 Windows PowerShell 기준이며, 각 묶음은 저장소 최상위 폴더에서 시작합니다.

### 화면만 실행

Node.js 26이 필요합니다. 처음에는 서버 없이 테스트 데이터(Mock)로 실행됩니다.

```powershell
cd frontend
npm ci
npm run dev
```

회원 웹은 http://localhost:5173 에서 열립니다. 관리자 웹은 `npm run dev:admin`으로 실행하고 http://localhost:5174 에서 엽니다.

### 서버와 함께 실행

Python 3.13, [uv](https://docs.astral.sh/uv/), Docker가 필요합니다.

1. 패키지를 설치하고 설정 파일을 만듭니다. 마지막 명령은 비밀 키로 쓸 값을 출력합니다.

   ```powershell
   uv sync
   Copy-Item backend/.env.example backend/.env
   uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```

2. `backend/.env`에서 아래 값을 고칩니다.

   - `DJANGO_SECRET_KEY`: 위에서 출력한 값
   - `POSTGRES_PASSWORD`: 로컬 DB에 쓸 비밀번호
   - `POSTGRES_PORT`: 이 저장소의 Docker 설정으로 켜면 5433
   - `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`: Neo4j가 없으면 모두 빈 값

3. DB와 서버를 켭니다.

   ```powershell
   docker compose -f backend/docker-compose.yml up -d
   uv run python backend/manage.py migrate
   uv run python backend/manage.py runserver 127.0.0.1:8000
   ```

4. `frontend/.env.development.local` 파일을 만들어 `VITE_USE_MOCK=false`를 적고, 다른 터미널에서 화면을 실행합니다.

테스트 회원, 관리자 계정, 콘텐츠와 챗봇 준비는 [backend/README.md](backend/README.md)를 참고하세요.

## 테스트

백엔드 테스트는 PostgreSQL이 켜져 있어야 합니다.

```powershell
uv run python backend/manage.py test backend
uv run python backend/manage.py test contents.tests contents.test_member_chat contents.test_admin_catalog
```

```powershell
cd frontend
npm test
npm run lint
npm run build
```

## 배포 환경

AWS 시드니 리전에 배포하도록 준비하고 있습니다. 화면은 S3와 CloudFront로 제공하고, API 서버는 EC2, 회원 DB는 RDS for PostgreSQL을 쓰는 구성입니다. 구성 파일은 작성했지만 AWS 리소스는 아직 만들지 않았습니다. Neo4j와 AI의 배포 방식은 정해지지 않았습니다.

만드는 방법은 [infra/aws/README.md](infra/aws/README.md)에 있습니다.

## 문서

| 문서 | 내용 |
|---|---|
| [문서 안내](docs/README.md) | 전체 문서 목록 |
| [인수인계](docs/handover/README.md) | 구현 상태와 구조 |
| [남은 작업](docs/handover/remaining.md) | 미완성 기능과 정할 것 |
| [정책](docs/policies/README.md) | 화면, 서버, API, DB, AI의 기준 |
| [화면 설계](docs/design/README.md) | 화면 구성과 흐름 |
| [프론트엔드](frontend/README.md) · [백엔드](backend/README.md) | 개발 방법과 설정 |
