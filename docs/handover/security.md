# 보안 적용 내용과 검증 방법

기준은 [security.md](../policies/security.md)에 있습니다. 여기에는 **코드에 적용된 것**과 **확인하는 방법**을 적습니다.

## 적용한 것

| 막을 것 | 적용한 방법 | 코드 |
|---|---|---|
| 비밀번호 반복 시도 | ID와 IP마다 횟수 제한. 동시에 보내도 셈 | `accounts/login_limits.py` |
| 로그인 가로채기 | 로그인할 때 세션 번호를 새로 만듦. 쿠키는 HTTPS로만 보내고 화면 코드가 읽지 못함 | `accounts/auth.py`, `config/settings.py` |
| 다른 사이트에서 보낸 요청 | 저장 요청마다 CSRF 토큰 확인. 로그인도 포함 | `config/api.py` |
| 다른 회원의 정보 조회 | 로그인한 회원으로만 찾음. 남의 것도 404 | `practice/records.py`, `practice/recordings.py` |
| 철회, 로그아웃, 탈퇴 뒤의 녹음 재생 | S3 주소를 주지 않음. 소리를 요청할 때마다 다시 확인. 재생 중인 화면은 멈추고 비움 | `practice/recordings.py`, `practice/views.py`, `frontend/src/session/stopSound.ts` |
| 녹음 버킷의 공개와 유출 | 공개 차단, 저장 암호화, HTTPS만, 서버의 네트워크에서만 읽기·쓰기·삭제 | `infra/aws/05-recordings.yaml` |
| 녹음을 잘못 지우는 것 | 덮어쓰기 거절, DB가 다르면 저장·재생·정리 중단, Save를 고른 녹음과 보관 폴더는 S3가 자동으로 지우지 않음 | `practice/s3.py`, `practice/bucket_owner.py` |
| 회원 주소에서 관리자 API 사용 | CloudFront와 Django 양쪽에서 404 | `infra/aws/04-web.yaml`, `config/sites.py` |
| 화면에 다른 코드 넣기 | 화면 파일에 CSP 등 보안 헤더 | `infra/aws/04-web.yaml` |
| 동의하지 않은 이용 | API의 기본 권한이 "동의한 회원" | `accounts/auth.py`, `config/settings.py` |
| 관리자 계정 도용 | OTP 필수, 15분·4시간 제한, 쿠키 분리 | `accounts/admin_auth.py`, `admin_otp.py` |
| 관리자의 기록 없는 조회 | 기록을 저장해야 응답. 저장한 기록은 DB가 수정·삭제를 거절 | `accounts/admin_log.py`, 마이그레이션 0007·0008 |
| 권한이 바뀌는 순간의 저장 | 회원 줄을 잠그고 로그인과 권한을 다시 확인 | `auth.lock_request`, `admin_auth.lock_request` |
| 개인정보가 저장되는 캐시 | API 응답에 `no-store` | `config/sessions.py` |
| 로그에 남는 개인정보 | 허용한 문구만 남기고 나머지는 숨김. 주소의 `?` 뒤와 잘못된 요청의 IP도 지움 | `config/logs.py`, `infra/aws/server/gunicorn.conf.py` |
| CloudWatch로 나가는 개인정보 | 허용 목록에 적은 모양의 줄만 보내고 나머지는 내용 전체를 숨김. 주소도 정한 낱말만 남김. 서버는 보내기만 되고 읽거나 지울 수 없음 | `infra/aws/server/monitor.py`, `07-monitoring.yaml` |
| 운영에서 개발 기능 사용 | 테스트 API, 가짜 데이터, Django 관리자 페이지를 막음 | `config/urls.py`, `accounts/local_only.py` |
| 빠진 설정으로 배포 | `check --deploy`가 오류로 알림 | `accounts/checks.py` |
| 서버로 직접 접속 | Private Subnet, 열린 포트 없음 | `infra/aws/01-network.yaml` |
| 서버가 뚫렸을 때의 피해 | 서버 계정은 DB 구조를 바꿀 수 없고 정해진 비밀 값만 읽음 | `infra/aws/02-server.yaml`, `server/setup_db.py` |
| DB 연결 가로채기 | 인증서를 확인하는 연결만 허용(`verify-full`) | `config/settings.py`, `03-database.yaml` |

`accounts/`, `practice/`, `config/`는 `backend/` 안의 폴더입니다.

## 개발 환경과 운영 환경의 차이

공용 개발 서버와 운영 환경은 아직 만들지 않았습니다. 공용 개발 서버 칸은 `infra/aws`의 파일에 적은 값이고, 운영 칸은 [security.md](../policies/security.md) 8장과 코드의 검사 기준이고, 확인한 결과가 아닙니다.

| 항목 | 로컬 개발 | 공용 개발 서버 (AWS) | 운영 |
|---|---|---|---|
| `DJANGO_DEBUG` | `True` | `False`. 아니면 서버가 켜지지 않음 | `False` |
| 데이터 | 직접 만든 테스트 데이터 | 가짜 회원과 합성 데이터만 | 실제 회원. 필수 작업과 승인이 끝난 뒤 |
| 테스트 데이터 만들기 | `TEST_DATA_DB`에 적은 내 컴퓨터의 DB에서만 | `TEST_DATA_HOST`, `TEST_DATA_DB`, DB 권한 `dev_test_data`가 모두 있어야 함 | **세 가지 모두 두지 않음** |
| 브라우저와의 연결 | HTTP | HTTPS. HTTP는 HTTPS로 이동 | HTTPS |
| 쿠키의 `Secure` | 끔 | 켬 | 켬 |
| HSTS | 0 | 3600초 | 3600초로 시작해 늘림 |
| 최소 TLS 버전 | 해당 없음 | 기본 주소(`*.cloudfront.net`)라 TLS 1.0도 받음. 바꿀 수 없음 | 도메인을 연결하고 TLS 1.2 이상 |
| 녹음 저장소 | 내 컴퓨터의 폴더 | 개발용 S3. 테스트 녹음만 | 없음. 개발과 다른 버킷과 권한으로 만들어야 함 |
| 녹음 제출 | 테스트 회원만 | 테스트 회원만 | **막혀 있음** |
| CloudFront와 서버 사이 | 해당 없음 | AWS 내부망 HTTP. 합성 데이터에만 허용한 예외 | **HTTPS 필수** |
| DB 연결 | 인증서 확인 안 함(기본값) | `verify-full` | `verify-full` |
| 서버의 DB 계정 | 테이블을 만들고 바꿀 수 있음 | 데이터 읽기·쓰기만 | 데이터 읽기·쓰기만. 관리자 활동 기록은 추가와 조회만 |
| 비밀 값 | `backend/.env` | Parameter Store SecureString | 개발과 다른 값. 저장 위치는 결정 필요 |
| 개발용 화면과 API(`/dev`, `/api/chat/`) | 열림 | 없음 | 없음 |
| 오류 로그 | 터미널에 자세히 나옴 | 허용한 문구와 코드 위치만 | 공용 개발 서버와 같음 |
| 서버 로그 보관 | 저장하지 않음 | 서버와 CloudWatch 모두 14일 | 결정 필요 |
| 서버의 종류(`APP_ENV`) | 비움 | `dev` | `production`. 없거나 틀리면 이메일과 Google 로그인이 막힘 |
| Google 로그인 | 개발용 클라이언트, `localhost` 주소 | 개발용 클라이언트, 회원 사이트 주소. **허용한 계정만.** 관리자 사이트에서는 404 | 다른 Google Cloud 프로젝트의 클라이언트 |
| 이메일 | 터미널에 출력하거나 보내지 않음 | SES. `EMAIL_ALLOWED_RECIPIENTS`의 시험용 주소로만. `*`는 무시 | SES. 모든 회원에게 보내려면 `*`를 직접 적어야 함 |
| DB 백업 | 없음 | 7일 | 추천은 7일. 확정 필요 |
| `check --deploy` | 필요 없음 | `accounts.W005`(테스트 데이터 가능)는 정상 | 오류와 `W002`~`W006`이 하나도 없어야 함 |

- 회원·관리자 권한 확인, OTP, CSRF, 로그인 횟수 제한, 세션 시간은 **모든 환경에서 같습니다.** 개발이라고 끄지 않습니다.
- 공용 개발 서버의 설정 파일(`infra/aws/server/settings.env`, `03-database.yaml`)을 운영에 그대로 쓰지 않습니다. 테스트 데이터 설정이 함께 들어갑니다.

## 비밀 값

| 환경 | 두는 곳 |
|---|---|
| 로컬 | `backend/.env`. GitHub에 올라가지 않음 |
| AWS 개발 서버 | Parameter Store의 SecureString. 서버가 켜질 때 읽고 디스크에 저장하지 않음 |

- 서버가 읽을 수 있는 이름은 `infra/aws/server/with_env.py`의 `ALLOWED`와 `02-server.yaml` 두 곳에 적습니다. 추가할 때 함께 고칩니다.
- 개발과 운영은 서로 다른 값을 씁니다. Google은 프로젝트부터 나눕니다.
- 이메일에는 비밀 값이 없습니다. 서버의 IAM 역할로 보냅니다.
- 인증 코드는 해시로만 저장하고, 로그에는 발송 실패의 종류만 남깁니다. Google의 `code`와 토큰도 남기지 않습니다.
- 비밀 값이 GitHub나 채팅에 올라가면 지우는 것으로 끝내지 않고 **바로 새로 만들어 바꿉니다.** 방법은 [operations.md](operations.md#비밀-값-바꾸기)에 있습니다.

## 검증 방법

### 1. 자동 테스트

```powershell
uv run python backend/manage.py test backend
```

| 확인하는 것 | 파일 |
|---|---|
| 로그인, 횟수 제한, 세션, CSRF | `backend/accounts/test_login.py`, `backend/config/tests.py` |
| Google 로그인과 가입 | `backend/accounts/test_google.py`. 실제 Google에는 연결하지 않음 |
| 개발 서버의 허용 계정, 목록에서 뺀 회원의 로그아웃, 틀린 설정 | `backend/accounts/test_google_access.py` |
| 이메일 받는 사람 제한, 서버 구분이 틀렸을 때, SES 오류, 다시 보내지 않기 | `backend/accounts/test_ses.py`. 실제 SES에는 연결하지 않음 |
| 이메일 권한, 콜백 주소, 서버가 읽는 이름 | `infra/aws/test_google_and_email.py` |
| 관리자 OTP, 권한, 활동 기록 | `backend/accounts/test_admin.py`, `test_admin_members.py` |
| 동의, 탈퇴 | `backend/accounts/test_consents.py`, `test_deletion.py` |
| 녹음, 평가 결과, 다른 회원 차단 | `backend/practice/tests.py`, `test_attempts.py`, `test_attempt_api.py`, `test_recordings.py` |
| 위의 녹음 테스트를 가짜 S3에서 한 번 더, 오류 구분, 동시 저장, DB 보호 | `backend/practice/test_s3.py`. 권한과 암호화는 확인하지 못함 |
| 버킷의 공개 차단, 암호화, 권한 설정 | `infra/aws/test_recordings.py` |
| 서버의 비밀 값 허용 목록, 배포 확인, 마이그레이션 판단 | `infra/aws/server/test_with_env.py`, `test_check.py`, `test_check_migrations.py` |
| 배포 복구와 DB 권한 | `infra/aws/server/test_server.sh`, `test_database.sh`. **쓰고 버리는 서버에서만** 실행 |

### 2. 운영 설정 검사

운영과 같은 환경변수를 넣고 실행합니다. 오류와 경고의 뜻은 [security.md](../policies/security.md) 8장에 있습니다.

```powershell
uv run --no-dev python backend/manage.py check --deploy
```

### 3. 실제 환경에서 확인

자동 테스트로는 알 수 없는 것입니다. 아래 두 목록을 모두 확인해야 하며 **지금은 모두 미검증**입니다.

- [security.md](../policies/security.md) 10장의 "(배포 전)" 항목
- [infra/aws/README.md](../../infra/aws/README.md#실제-aws에서-확인할-것)의 확인 목록. CloudFront, 화면 배포, 녹음의 목록은 따로 있음

CloudFront는 `check_web.py`와 `check_login.py`, 녹음 S3는 서버의 `check_recording_storage`로 확인합니다. 회원 데이터는 바뀌지 않습니다.

### 새 기능을 넣을 때

- [ ] 로그인하지 않은 요청과 다른 회원의 번호로 보낸 요청이 거절된다.
- [ ] 권한을 따로 적은 API(`permission_classes`)는 까닭이 있다.
- [ ] 저장하는 기능은 `lock_request()` 안에서 저장한다.
- [ ] 새 로그 문구를 `config/logs.py`의 `ALLOWED_TEXTS`에 넣었고, 개인정보가 들어가지 않는다. `monitor.py`는 이 목록을 그대로 쓴다. `monitor.py`의 `LINES`나 `PATH_WORDS`를 늘렸으면 회원이 정할 수 있는 값이 들어가지 않는지 확인했다.
- [ ] 관리자 기능은 `AdminView`를 쓰고 활동 기록을 남긴다.

## 정책과 아직 다른 곳

| 정책 | 지금 |
|---|---|
| 배포 서버의 비밀 값은 AWS Secrets Manager(추천) | 개발 서버는 Parameter Store SecureString. 운영에서 쓸 곳은 정해야 함 |
| CloudFront와 서버 사이도 HTTPS | 개발 환경은 AWS 내부망의 HTTP. 합성 데이터만 쓰고, 운영 전에 HTTPS 적용 |
| 서버의 DB 계정은 관리자 활동 기록에 추가와 조회 권한만 | 수정·삭제 권한이 있고 DB 트리거가 막음 |
| 배포 과정에서 `check --deploy`를 실행 | PR 자동 검사만 가짜 값으로 실행. 개발 서버의 `up-deploy`는 기본 `check`만 하므로 운영 배포를 만들 때 넣어야 함 |
| 회원별 사용량 제한(녹음, 챗봇) | 없음. 실제 회원에게 열기 전에 필요 |
| 만료된 세션 목록의 IP와 브라우저 정보를 자동 삭제 | 없음. 보관 기간 미정 |
