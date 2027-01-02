# 전체 시스템 아키텍처

## 구성

```mermaid
flowchart LR
  M[회원 웹<br/>React] --> D
  A[관리자 웹<br/>React] --> D
  D[Django API] --> P[(PostgreSQL<br/>회원, 동의, 연습, FAQ, 문의)]
  D --> N[(Neo4j<br/>동작 콘텐츠)]
  D -.-> G[Google 로그인]
  D -.-> E[이메일 발송, SES]
  D -.-> R[녹음 저장소]
  D -.-> S[STT, AI 평가]
```

점선은 아직 실제 서비스에 연결하지 않은 것입니다.

| 부분 | 기술 | 코드 | 상태 |
|---|---|---|---|
| 회원 웹 | React, TypeScript, Vite | `frontend/src` | 구현됨. 큐잉 연습은 화면만 있고 마이크와 평가는 연결 전 |
| 관리자 웹 | 위와 같음. 별도 사이트로 빌드 | `frontend/admin` | 구현됨. 운영 현황은 PostgreSQL 집계 사용 |
| API 서버 | Python 3.13, Django 5.2, Django REST Framework | `backend` | 구현됨 |
| 회원·기록 DB | PostgreSQL 16 | `backend/*/models.py` | 구현됨 |
| 콘텐츠 DB | Neo4j | `backend/contents/catalog.py` | 로컬 연결만 구현됨. AWS 배포 방식은 미정 |
| 녹음 저장소 | 로컬 폴더, S3 | `backend/practice/storage.py`, `s3.py` | 로컬은 구현됨. S3는 미검증 |
| STT, AI 평가 | 없음 | 연결할 함수만 있음: `backend/practice/attempts.py` | 없음 |

패키지 버전은 `pyproject.toml`과 `uv.lock`, `frontend/package.json`과 `package-lock.json`이 기준입니다.

## AWS 구성

```mermaid
flowchart LR
  U[브라우저] -- HTTPS --> C[CloudFront<br/>회원 사이트, 관리자 사이트]
  C --> F[(화면 파일 S3)]
  C -- VPC origin --> S
  subgraph V[VPC, 시드니]
    S[Private Subnet<br/>EC2: Django, Gunicorn] --> B[(DB Subnet<br/>RDS PostgreSQL)]
    S --> T[Public Subnet<br/>NAT Gateway]
  end
  T --> I[Google, 이메일, Parameter Store]
  S -- VPC endpoint --> R[(녹음 S3)]
```

모두 CloudFormation 파일이 있습니다. **AWS에는 아직 아무것도 만들지 않았습니다.** 만드는 방법은 [aws.md](aws.md)에 있습니다.

## 이렇게 만든 이유

| 선택 | 이유 |
|---|---|
| 화면은 Django만 호출 | 로그인, 동의, 권한을 한곳에서 확인. 외부 AI 키와 DB 주소가 브라우저에 나가지 않음 |
| 회원 웹과 관리자 웹을 따로 빌드 | 관리자 코드가 회원에게 전달되지 않음. 쿠키와 로그인도 분리 |
| 로그인은 토큰 대신 서버 세션 | 로그아웃, 탈퇴, 권한 해제를 바로 적용할 수 있음 |
| 화면과 API를 같은 주소로 제공 | 다른 주소끼리의 쿠키·CORS 설정이 필요 없음. 로컬은 Vite 프록시가 맡고, AWS는 CloudFront가 맡음 |
| 회원 주소와 관리자 주소에서 서로의 API를 막음 | CloudFront의 설정이 틀려도 Django가 한 번 더 막음 |
| 녹음은 S3 주소를 주지 않고 Django가 읽어서 보냄 | S3의 임시 주소는 취소할 수 없음. 서버를 거치면 철회와 로그아웃이 바로 적용됨 |
| 회원 정보는 PostgreSQL, 교재·동작은 Neo4j | 회원 기록은 제약과 트랜잭션이, 교재·동작은 관계와 벡터 검색이 필요. Neo4j에는 회원 정보를 넣지 않음 |
| 로드밸런서 없이 EC2 1대로 시작 | 개발 서버의 비용을 줄임. 배포할 때 몇 초 동안 응답하지 않음 |
| 서버와 DB를 Private Subnet에 둠 | 인터넷에서 직접 접속할 수 없음 |

## 요청이 처리되는 순서

모든 `/api/v1` 요청은 아래 순서로 지나갑니다.

1. `config/views.py`의 `health_check`: `/healthz`만 바로 답합니다. DB는 보지 않습니다. 배포한 서버에서는 이어서 `config/sites.py`가 회원 주소와 관리자 주소의 API를 나눕니다.
2. `config/sessions.py`: 주소가 `/api/v1/admin`이면 관리자 쿠키, 아니면 회원 쿠키를 읽습니다.
3. 로그인 확인: 회원은 `accounts/auth.py`, 관리자는 `accounts/admin_auth.py`
4. 권한 확인: 따로 적지 않은 API는 **약관과 개인정보에 동의한 회원**만 쓸 수 있습니다.
5. 각 기능의 `views.py`가 입력을 확인하고 처리합니다. 데이터를 바꿀 때는 `lock_request()` 안에서 로그인과 권한을 다시 확인합니다.
6. 오류는 `config/api.py`가 같은 JSON 형식(`code`, `message`, `details`)으로 바꿉니다.

주소와 응답 형식은 [api.md](../policies/api.md), 권한 종류는 api.md 2장에 있습니다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `backend/config` | 설정, 공통 API 형식, 세션, 로그, 주소 등록 |
| `backend/accounts` | 회원, 동의, 로그인, 탈퇴, 관리자 인증 |
| `backend/practice` | 연습 기록, 녹음, 평가 결과 |
| `backend/contents` | 콘텐츠, FAQ, 챗봇, 교재 검색 실험 |
| `backend/inquiries` | 문의와 답변 |
| `frontend/src` | 회원 웹. 폴더 설명은 [frontend/README.md](../../frontend/README.md) |
| `frontend/admin` | 관리자 웹 |
| `infra/aws` | CloudFormation 파일 |
| `infra/aws/server` | 서버 설치, 배포, 확인 명령과 그 테스트 |
| `.github/workflows` | PR 자동 검사 |
| `docs/policies` | 정책과 기준 |
| `docs/design` | 화면설계서와 화면 흐름 |

## 환경

| 환경 | 구분하는 값 | 데이터 |
|---|---|---|
| 로컬 개발 | `DJANGO_DEBUG=True` | 직접 만든 테스트 데이터만 |
| 공용 개발 서버(AWS) | `DJANGO_DEBUG=False`, `TEST_DATA_HOST`와 `TEST_DATA_DB`가 있음 | 가짜 회원과 합성 데이터만 |
| 운영 | `DJANGO_DEBUG=False`, 위의 두 값이 없음 | 아직 만들지 않음 |

코드는 하나이고 환경변수로만 나눕니다. 환경변수 목록은 [backend/README.md](../../backend/README.md)의 "운영 설정"과 `backend/.env.example`에 있습니다.
