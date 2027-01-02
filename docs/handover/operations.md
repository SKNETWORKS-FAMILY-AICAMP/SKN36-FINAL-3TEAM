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
| 상태 확인과 로그 전송. 문제가 있으면 이메일 | 5분마다 | `united-pilates-monitor.timer`, CloudWatch 알람 |
| 한 달·하루 비용 알림 | 청구 자료가 갱신될 때. 하루쯤 늦음 | AWS Budgets |

아직 자동으로 하지 않는 일: 오래 걸린 분석 정리(`fail_late()`). 남은 녹음이 있다는 것만 알립니다.

## 사람이 하는 일

| 언제 | 할 일 |
|---|---|
| 매주 | `sudo up-deploy --status`, `sudo up-check`, `systemctl status united-pilates-cleanup` 확인. 모니터링 자체의 문제는 `sudo journalctl -u united-pilates-monitor -n 20`에서 `failed`를 찾음. 15분 이어지면 `monitoring-failed`도 옴 |
| 매월 | SES의 반송·신고 비율, AWS 비용, `check_resources.py`로 안 쓰는 리소스 확인. 패키지의 보안 업데이트 확인 |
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

## 알림이 왔을 때

메일 제목의 알람 이름을 찾습니다. 이름 앞에는 `united-pilates-dev-`가 붙습니다. 문제가 풀리면 `OK` 메일이 옵니다. 메일에는 개수와 시간만 있고 회원 정보는 없습니다.

| 알람 | 뜻 | 먼저 할 일 |
|---|---|---|
| `server-down` | Django가 답하지 않거나, 10분 동안 서버에서 신호가 없음 | 회원 사이트가 열리는지 봄. 열리면 monitor.py나 NAT Gateway의 문제: `systemctl status united-pilates-monitor.timer`. 열리지 않으면 `sudo up-deploy --status` |
| `server-hardware` | AWS가 서버 컴퓨터의 문제를 찾음 | EC2에서 중지했다가 시작. 그래도 안 되면 [서버를 다시 만듦](../../infra/aws/README.md#서버를-다시-만들-때) |
| `database-down` | 서버는 켜졌는데 DB를 읽지 못하거나, 등록했던 약관이 사라짐 | RDS 화면의 상태, `sudo up-check`. `Consent text is missing`이면 약관을 다시 등록 |
| `site-down` | 서버는 켜졌는데 공개 주소의 화면이나 API가 안 됨 | `check_web.py`. 화면 배포, CloudFront와 서버의 연결 확인 |
| `deploy-failed` | 마지막 배포가 실패했거나, 실행 중인 버전이 기록과 다름. **이전 버전으로 자동 복구됐어도 옴** | `sudo up-deploy --status`. `State`가 `OK`이면 서비스는 정상이고 고쳐서 다시 배포. 배포가 성공해야 풀림 |
| `cleanup-late` | 녹음 정리가 45분 동안 성공하지 못함. 24시간이 지난 녹음이 남음 | `systemctl status united-pilates-cleanup.timer`, `sudo journalctl -u united-pilates-cleanup -n 30` |
| `recordings-overdue` | 48시간이 지난 임시 녹음이 있음 | `cleanup-late`가 없으면 분석이 멈춘 연습의 녹음일 때가 많음. `sudo up-manage clear_recordings --compare`로 확인. 정리 방법은 분석 담당과 정함 |
| `server-errors` | API가 5xx로 답했거나 처리하던 프로그램이 죽음 | `sudo journalctl -u united-pilates -n 100`. 아래 표의 "API가 500" |
| `monitoring-failed` | 서비스는 정상일 수 있지만, 상태 확인이나 로그 전송이 15분 넘게 실패함 | `sudo journalctl -u united-pilates-monitor -n 30`에서 `failed`를 찾고 아래 [모니터링이 실패할 때](#모니터링이-실패할-때)를 봄 |
| `memory-high`, `disk-high` | 메모리 85%가 15분, 또는 디스크 80% | `free -m`, `df -h`, `sudo du -xsh /opt/united-pilates/* /var/log`. 서버를 다시 켜면 메모리는 비워짐 |
| `server-cpu` | CPU 크레딧이 거의 없어 곧 느려짐 | `top`으로 무엇이 쓰는지 확인. 계속되면 서버 크기를 정해야 함 |
| `database-storage`, `database-cpu` | DB의 남은 공간 4GB 미만, 또는 CPU 50%가 30분 | RDS 화면의 지표. 공간은 늘릴 수만 있고 줄일 수 없음 |
| RDS 이벤트 메일 | DB가 멈춤, 켜짐, 복구됨. 중지한 DB는 7일 뒤 저절로 켜짐 | 예정한 일이면 할 일 없음 |
| `daily`, `monthly` 예산 메일 | 하루나 한 달 비용이 한도를 넘음 | Billing에서 서비스별 금액, `python3 infra/aws/check_resources.py` |

- 예정한 작업 중에는 알림이 정상입니다. 서버를 멈추면 `server-down`, DB를 복원하는 동안에는 `cleanup-late`와 `site-down`이 옵니다. **끝난 뒤 모두 `OK`가 됐는지 확인합니다.**
- 서버를 멈추고 하는 마이그레이션이 10분을 넘으면 `server-down`이 옵니다. 배포를 끊지 않고 기다립니다.
- 콘텐츠와 챗봇을 연결하기 전, 약관을 등록하기 전의 503은 알리지 않습니다. 연결하거나 등록한 뒤에는 저절로 장애로 셉니다. 기준은 [정상인 503](../../infra/aws/README.md#정상인-503)에 있습니다.
- `server-down`이 아닌 알람은 확인하지 못하면 상태를 바꾸지 않습니다. `monitoring-failed`가 와 있는 동안에는 다른 알람의 `OK`를 믿지 않습니다.

### 모니터링이 실패할 때

실패한 부분만 빠지고 나머지는 계속 보냅니다. 고치면 다음 실행부터 0으로 돌아가고, 약 10분 안에 `OK` 메일이 옵니다. `database-down`이 함께 왔으면 DB부터 고칩니다. 녹음을 셀 수 없는 것이 그 때문입니다.

| 로그의 이름 | 뜻 | 할 일 |
|---|---|---|
| `Logs failed: ... AccessDenied` | 로그를 보낼 권한이나 로그 그룹이 없음 | 모니터링 스택과 서버 권한 확인. 고치면 빠진 로그부터 이어서 감 |
| `Logs failed: CloudWatch refused N new lines` | AWS가 미래의 로그로 보고 거절. 저절로 다시 보냄 | `timedatectl`로 서버의 시계 확인 |
| `Logs failed: CloudWatch refused N old lines` | 14일이 지나 CloudWatch에 남길 수 없음 | 더 할 일 없음. 다음 번에 풀림 |
| `Sites failed: SITES_READY is gone` | 있던 주소 값이 Parameter Store에서 사라져 DB와 사이트를 확인하지 못함 | 값을 되돌림. CloudFront를 일부러 지웠으면 `/var/lib/united-pilates-monitor/state.json`을 지움 |
| `Sites failed: aws ...` | Parameter Store를 읽지 못함 | 서버 권한과 NAT Gateway 확인 |
| `DeployOk failed` | 배포 상태를 확인하지 못함. 배포 실패와는 다름 | `sudo up-deploy --status` |
| `OverdueRecordings failed` | 오래된 녹음을 세지 못함. 고칠 때까지 5분마다 다시 셈 | `sudo up-manage clear_recordings --count-overdue` |
| `State failed` | 상태 파일을 저장하거나 읽지 못함 | `df -h`. 깨진 파일은 저절로 새로 만듦 |
| `Run failed: the last run did not finish` | 지난 실행이 시간이나 메모리 한도에서 꺼짐 | `systemctl status united-pilates-monitor`, `free -m` |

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
| 챗봇이 503 | 배포 서버의 Ask AI 검색 설정, `manual_revision list`에서 교재가 `active`이고 외부 AI 승인이 있는지, `OPENAI_API_KEY`와 OpenAI 사용 한도 확인 |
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
