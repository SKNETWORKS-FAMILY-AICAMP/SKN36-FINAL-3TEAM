# 유지보수와 장애 복구

서버 명령은 AWS 개발 서버 기준입니다. 실제 AWS에서는 아직 해 보지 않았습니다. 자세한 순서는 [infra/aws/README.md](../../infra/aws/README.md)에 있습니다.

## 자동으로 하는 일

| 일 | 주기 | 하는 곳 |
|---|---|---|
| 만료된 세션, 오래된 로그인 시도 기록, 만료된 녹음 삭제 | 15분마다 | `united-pilates-cleanup.timer` |
| Feedback only의 7일이 지난 임시 녹음 삭제. 위의 정리가 멈췄을 때의 보조 수단. **서버를 끄거나 DB와 연결을 끊어도 계속됨** | 하루 단위 | 녹음 S3의 수명 주기 규칙 |
| 꺼진 서버 다시 켜기 | 5초 뒤 | `united-pilates.service` |
| 끊긴 배포 되돌리기 | 바로 | `united-pilates-recover.path` |
| DB 백업 | 매일. 7일 보관 | RDS |

아직 자동으로 하지 않는 일: 오래 걸린 분석 정리(`fail_late()`), 장애 알림([STEP 9에 꼭 넣을 알림](remaining.md#step-9에-꼭-넣을-알림))

## 사람이 하는 일

| 언제 | 할 일 |
|---|---|
| 매주 | `sudo up-deploy --status`, `sudo up-check`, `systemctl status united-pilates-cleanup` 확인. 녹음 정리가 실패한 동안에는 24시간이 지난 녹음이 지워지지 않음. 모니터링이 생기기 전까지 필요 |
| 매월 | SES의 반송·신고 비율, AWS 비용, 디스크, RDS CPU 확인. 패키지의 보안 업데이트 확인 |
| 관리자가 바뀔 때 | 새 관리자는 `create_admin`, 그만둔 관리자는 `revoke_admin`. 계정을 같이 쓰지 않음 |
| 3개월마다 | 백업에서 복원해 보기 |

주기는 권장이고 확정된 운영 기준이 아닙니다. 복원 주기만 [security.md](../policies/security.md) 8장의 추천입니다.

### 패키지 업데이트

1. 백엔드는 `uv lock --upgrade-package 패키지이름`, 화면은 `frontend`에서 `npm update 패키지이름`을 실행합니다.
2. 테스트를 모두 실행하고, 잠금 파일(`uv.lock`, `package-lock.json`)을 함께 PR에 올립니다.
3. 자동 검사가 통과하면 배포합니다.

Python은 `infra/aws/server/python-version`, uv는 `infra/aws/server/setup.sh`에서 정합니다. Django는 5.2에 고정했습니다. 다음 버전으로 올리는 것은 따로 시험한 뒤에 합니다.

### 관리자 명령

서버에서는 `sudo up-manage` 뒤에, 로컬에서는 `uv run python backend/manage.py` 뒤에 적습니다.

| 할 일 | 명령 |
|---|---|
| 관리자 만들기 | `create_admin` |
| OTP를 잃어버렸거나 잠김 | `reset_admin_otp`. 본인인지 먼저 확인 |
| 관리자 권한 해제 | `revoke_admin` |
| 관리자 비밀번호 변경 | `changepassword 아이디` |

비밀번호와 OTP 키가 화면에 나오므로 녹화와 세션 기록을 끄고 실행합니다.

### 비밀 값 바꾸기

| 값 | 바꾸는 방법 | 바꾸면 생기는 일 |
|---|---|---|
| `DJANGO_SECRET_KEY` | Parameter Store에서 바꾸고 서버를 다시 켬 | 모든 회원과 관리자가 로그아웃됨 |
| `POSTGRES_PASSWORD`, `MIGRATE_PASSWORD` | Parameter Store에서 바꾸고 `sudo up-setup-db`, 서버 다시 켜기 | 바꾸는 동안 잠깐 DB 연결이 끊길 수 있음 |
| `OTP_ENCRYPTION_KEYS` | 새 키를 맨 앞에 추가하고 예전 키는 뒤에 둠 | 그대로 로그인됨. **예전 키를 지우면** 그 키로 저장한 관리자는 OTP를 다시 등록 |
| `GOOGLE_CLIENT_SECRET` | Google Cloud에서 새 비밀 값을 추가하고 Parameter Store에서 바꾼 뒤 서버를 다시 켬. 로그인이 되면 예전 값을 지움 | 없음. 로그인한 회원은 그대로 |
| `GOOGLE_ALLOWED_ACCOUNTS` (개발 서버) | Parameter Store에서 바꾸고 서버를 다시 켬 | 뺀 계정은 다음 요청에서 로그아웃됨. 비우면 Google 회원이 모두 로그아웃됨 |
| 이메일 | 비밀 값이 없음. 주소는 이메일 스택에서 바꾸고 새 주소를 인증 | 인증하기 전에는 보내지 못함 |

서버를 다시 켜는 명령은 `sudo systemctl restart united-pilates`입니다. OTP 키가 **유출**됐으면 새 키를 추가하는 것으로 끝내지 않고 모든 관리자의 OTP를 초기화한 뒤 예전 키를 지웁니다.

## 장애가 났을 때

먼저 두 명령을 실행하고 표에서 찾습니다.

```bash
sudo up-deploy --status
sudo up-check
```

| 증상 | 확인할 것 | 할 일 |
|---|---|---|
| `State`가 `OK`가 아님 | [상태별 할 일](../../infra/aws/README.md#자동-복구가-실패했을-때) | 표대로 처리 |
| 배포가 실패함 | 배포 화면의 마지막 줄 | 이전 버전이 켜져 있으면 고쳐서 다시 배포 |
| `NEEDS ATTENTION`이고 서버가 꺼져 있음 | 화면에 `previous version cannot use the changed database`가 있는지 | 있으면 [DB가 바뀌어 되돌릴 수 없을 때](../../infra/aws/README.md#db가-바뀌어-되돌릴-수-없을-때). **서버를 직접 켜지 않음** |
| 서버는 켜졌는데 API가 500 | `sudo journalctl -u united-pilates -n 100` | 로그의 오류 종류와 코드 위치를 확인. 방금 배포했다면 `--rollback` |
| `Database`가 `FAILED` | RDS 화면의 상태, 저장 공간, 재부팅 여부 | RDS가 정상이면 비밀번호와 보안 그룹 확인 |
| `Migrations`가 `FAILED` | 적용하지 않은 마이그레이션이 있거나 권한이 바뀜 | `up-deploy dev --migrate` 또는 `up-setup-db` |
| 데이터가 잘못되거나 지워짐 | 언제부터인지 | 먼저 서버와 정기 정리를 멈추고 외부 접근을 막은 뒤 [백업에서 복원하기](../../infra/aws/README.md#백업에서-복원하기) |
| 서버에서는 `up-check`가 `OK`인데 인터넷에서 502나 504 | 서버 보안 그룹의 CloudFront 규칙, 서버를 다시 만든 뒤 CloudFront에 붙였는지 | [여는 순서](../../infra/aws/README.md#만들고-여는-순서)의 2번부터 다시. 확인은 `check_web.py` |
| 화면 배포가 `BROKEN`이나 잠금으로 멈춤 | `deploy_web.py`의 `--history` | [화면이 정상이 아닐 때](../../infra/aws/README.md#화면이-정상이-아닐-때), [도중에 꺼졌을 때](../../infra/aws/README.md#도중에-꺼졌을-때) |
| `united-pilates-cleanup`이 `failed` | `sudo journalctl -u united-pilates-cleanup -n 30` | 버킷이 다른 DB의 것이라고 나오면 **먼저 올바른 DB인지 확인**하고 [DB를 복원한 뒤](../../infra/aws/README.md#db를-복원한-뒤) |
| 서버에 접속할 수 없음 | NAT Gateway가 켜져 있는지 | 꺼져 있으면 켬. 그래도 안 되면 [서버를 다시 만듦](../../infra/aws/README.md#서버를-다시-만들-때). CloudFront를 먼저 떼야 함 |

### 기능별 증상

| 증상 | 원인 |
|---|---|
| 회원이 로그인 뒤 약관 화면에서 503 | DB에 약관 문구가 없음 |
| 관리자 로그인이 503 | `OTP_ENCRYPTION_KEYS`가 없거나 틀림 |
| 관리자 콘텐츠와 회원 콘텐츠가 503 | Neo4j 설정이 없거나 연결되지 않음. AWS 개발 서버에서는 지금 정상적인 결과 |
| 챗봇이 503 | 배포 서버의 Ask AI 검색 설정, Neo4j 연결과 로컬 Ollama 실행 상태 확인 |
| Google 로그인이 안 됨 | [증상별 할 일](../../infra/aws/README.md#google-로그인이-안-될-때). UP 회원의 로그인에는 영향 없음 |
| 탈퇴 코드 요청이 503 | 개발 서버에서 목록에 없는 주소이면 정상. 아니면 [이메일이 안 갈 때](../../infra/aws/README.md#이메일이-안-갈-때) |
| 녹음 제출이 404 | 테스트 회원이나 테스트 DB가 아님 |
| 녹음 제출이나 재생이 503 | 녹음 저장소가 없거나, DB를 복원한 뒤 [다시 연결](../../infra/aws/README.md#db를-복원한-뒤)하지 않았거나, S3의 권한·연결 문제. 서버에서 `check_recording_storage` 실행 |
| 저장한 녹음이 재생되지 않음(404) | 녹음 동의를 철회함, 만료, 삭제. 다시 동의하면 남아 있는 녹음은 재생됨 |
| 모든 회원이 함께 로그인 제한에 걸림 | `TRUSTED_PROXY_COUNT`가 실제 프록시 수보다 작음 |
| 같은 주소로 끝없이 이동 | 앞단이 `X-Forwarded-Proto: https`를 넣지 않거나 `TRUST_PROTO_HEADER`가 꺼짐 |
| 모든 요청이 400 | `ALLOWED_HOSTS`에 접속한 주소가 없음. CloudFront를 만든 뒤 서버를 다시 켜지 않았을 때도 생김 |
| 모든 API가 JSON이 아닌 403 | HTTP로 접속했거나, CloudFront에서 서버를 뗀 상태(`ConnectServer=false`) |
| 회원 주소에서 관리자 API가 404 | 정상. 관리자 주소에서만 열림 |

### 복구 원칙

- 서버는 고치지 않고 다시 만들 수 있습니다. 서버에는 데이터가 없습니다.
- DB는 지우거나 덮어쓰지 않습니다. 복원은 항상 새 DB로 하고, 확인한 뒤 바꿉니다.
- DB를 복원할 때는 서버와 정기 정리를 멈추고, 외부 접근을 막고, 녹음 버킷의 연결을 끊습니다. 동의·탈퇴 이력 복원, 모두 로그아웃, 데이터 검증이 끝난 뒤에만 외부를 열고, 정리는 마지막에 켭니다.
- 지운 녹음은 되살릴 수 없습니다. 버전 관리도 백업도 없습니다. S3의 `original/`은 자동으로 지우지 않습니다.
- 이메일을 넣기 전 버전으로 되돌리면 Google 로그인의 허용 목록도 없어집니다. 먼저 [Google 값을 지웁니다](../../infra/aws/README.md#이메일을-넣기-전-버전에서-바꾸거나-되돌리기).
- 코드는 되돌려도 DB는 되돌리지 않습니다. 고치는 마이그레이션을 새로 만듭니다.
- 백업을 복원하면 그 뒤에 삭제한 회원 정보가 되살아납니다. 실제 삭제 기능을 만들 때 다시 지우는 절차도 함께 만들어야 합니다.
