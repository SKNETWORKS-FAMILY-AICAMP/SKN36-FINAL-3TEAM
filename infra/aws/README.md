# AWS 개발 환경

공용 개발 서버를 CloudFormation으로 만드는 파일입니다. 리전은 시드니(`ap-southeast-2`)이고, 이 프로젝트만 쓰는 AWS 계정에 만듭니다.

이 저장소는 공개되어 있습니다. **계정 번호, 이메일, 서버 주소, 비밀 값을 이 폴더에 적지 않습니다.** 필요한 값은 AWS 화면에서만 넣습니다.

## 만드는 순서

| 순서 | 파일 | 스택 이름 | 만드는 것 | 비용 |
|---|---|---|---|---|
| 0 | `00-budget.yaml` | `united-pilates-dev-budget` | 계정 전체의 월·하루 비용 이메일 알림 | 무료 |
| 1 | `01-network.yaml` | `united-pilates-dev-network` | VPC, Subnet, 라우팅, 보안 그룹 | NAT Gateway를 켜기 전까지 무료 |
| 2 | `02-server.yaml` | `united-pilates-dev-server` | Django 서버와 서버의 권한 | 유료. NAT Gateway도 켜야 함 |
| 3 | `03-database.yaml` | `united-pilates-dev-database` | 개발용 PostgreSQL과 접속 주소 설정 | 유료. 한 달에 약 21달러 |
| 4 | `04-web.yaml` | `united-pilates-dev-web` | 회원·관리자 사이트의 CloudFront, 서버로 가는 길, 화면용 S3 | 개발에서 쓰는 양은 무료 범위 |
| 5 | `05-recordings.yaml` | `united-pilates-dev-recordings` | 녹음용 비공개 S3와 서버 권한 | 테스트 녹음 1,000개에 한 달 약 0.05달러 |
| 6 | `06-email.yaml` | `united-pilates-dev-email` | 이메일 발신 주소와 서버 권한 | 1,000통에 0.10달러 |
| 7 | `07-monitoring.yaml` | `united-pilates-dev-monitoring` | 장애 알림, 서버 로그와 서버 권한 | 한 달 약 0.40달러. 무료 범위를 다 쓰면 약 4.6달러 |

화면 파일은 스택을 만든 뒤 [화면 배포](#화면-배포)의 명령으로 올립니다. Neo4j는 담당자와 협의할 때까지 만들지 않습니다. 그동안 관리자 콘텐츠 등록 API는 이 서버에서 503으로 답합니다.

### AWS 화면에서 만들기

1. AWS에 관리자 권한이 있는 IAM 사용자로 로그인하고 오른쪽 위에서 **Sydney**를 고릅니다. 루트 사용자는 쓰지 않습니다.
2. CloudFormation에서 **Create stack**, **With new resources**를 누르고 파일을 올립니다.
3. 스택 이름과 값을 넣습니다.
   - `00-budget.yaml`: `AlertEmail`에 알림을 받을 이메일
   - `01-network.yaml`: `CreateNatGateway`는 `false` 그대로
   - `02-server.yaml`: 아래 [서버](#서버)에서 준비한 `ImageId`와 `CommitSha`
   - `03-database.yaml`: 바꿀 값 없음. 아래 [DB](#db)에서 비밀번호를 먼저 준비
   - `04-web.yaml`: 처음에는 바꿀 값 없음. 만든 뒤 한 번 더 업데이트해야 함. 아래 [CloudFront](#cloudfront) 참고
   - `05-recordings.yaml`: 바꿀 값 없음. 네트워크 스택이 먼저 최신이어야 함. 아래 [녹음](#녹음) 참고
   - `06-email.yaml`: `FromAddress`와 `TestRecipients`. 아래 [이메일](#이메일) 참고
   - `07-monitoring.yaml`: `AlertEmail`. 아래 [모니터링](#모니터링) 참고
4. 스택 옵션에서 **Termination protection**(종료 방지)을 켭니다.
5. 만든 뒤 상태가 `CREATE_COMPLETE`인지 확인합니다.

비용 알림은 이 AWS 계정의 **전체 비용**(모든 리전과 서비스, 크레딧을 빼기 전)을 기준으로 합니다. 월 금액은 세금을 포함하고 하루 금액(`DailyLimitUsd`, 4달러)은 뺍니다. 리소스를 멈추지는 않습니다.

Subnet의 가용 영역은 시드니의 `a`와 `b`로 고정했습니다. 만든 뒤에 가용 영역이나 주소 범위를 바꾸면 Subnet이 새로 만들어지므로 바꾸지 않습니다.

바꿀 때는 바로 업데이트하지 않고 **Change set**(변경 목록)을 먼저 만듭니다. `Replacement`가 `True`이거나 `Remove`가 있으면 까닭을 확인할 때까지 실행하지 않습니다. NAT Gateway를 끌 때의 `Remove` 3개는 정상입니다.

## NAT Gateway 켜고 끄기

NAT Gateway는 켜져 있는 시간만큼 비용이 나옵니다. 공인 IP를 포함해 한 달에 약 47달러이고, 처리한 데이터 1GB마다 0.059달러가 더 나옵니다.

- **켜기**: 서버를 만들 때(STEP 3) `CreateNatGateway`를 `true`로 바꿔 네트워크 스택을 업데이트합니다. NAT Gateway, 공인 IP, 라우팅 1개가 추가됩니다.
- **끄기**: `false`로 되돌리면 세 개가 지워지고 비용이 멈춥니다. 다시 켜면 공인 IP가 바뀝니다.
- 꺼져 있는 동안에는 서버 접속(Session Manager), Google 로그인, 이메일, 로그 전송, 패키지 설치가 되지 않습니다.

## 서버

서버에는 데이터를 저장하지 않습니다. 문제가 생기면 스택을 지우고 다시 만들 수 있습니다. CloudFront를 만든 뒤라면 [서버를 다시 만들 때](#서버를-다시-만들-때)의 순서를 먼저 봅니다.

### 만들기 전에

1. `CreateNatGateway`를 `true`로 바꿉니다. 꺼져 있으면 설치하지 못하고 실패합니다.
2. Systems Manager의 **Parameter Store**에 비밀 값 두 개를 **SecureString**, KMS 키는 기본값(`alias/aws/ssm`)으로 넣습니다. 채팅, GitHub, 문서에는 적지 않습니다.

   | 이름 | 값 |
   |---|---|
   | `/united-pilates/dev/app/DJANGO_SECRET_KEY` | `backend/README.md`의 명령으로 새로 만든 값 |
   | `/united-pilates/dev/app/POSTGRES_PASSWORD` | 새로 만든 DB 비밀번호. 로컬에서 쓰는 값과 다르게 |

3. 서버 이미지 번호를 확인합니다. AWS 화면 위쪽의 **CloudShell**에서 실행합니다.

   ```bash
   aws ssm get-parameter --region ap-southeast-2 --query Parameter.Value --output text \
     --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64
   ```

   나온 `ami-` 번호를 `ImageId`에 넣습니다. 스택을 업데이트할 때는 바꾸지 않습니다. 바꾸면 서버가 새로 만들어집니다.

4. 처음 설치할 커밋을 [기준 커밋](#기준-커밋)에 따라 정하고, 40자리 SHA를 `CommitSha`에 넣습니다. 브랜치 이름은 받지 않으므로, 확인한 코드만 설치됩니다. 스택을 업데이트할 때는 바꾸지 않습니다. 코드는 `up-deploy`로 바꿉니다.

만들 때 IAM 리소스를 만든다는 확인란이 나오면 체크합니다. 설치가 끝나고 서버가 응답해야 `CREATE_COMPLETE`가 됩니다. 15분 안에 끝나지 않으면 실패로 처리하고 서버를 지웁니다.

### 기준 커밋

**AWS는 모니터링(`07-monitoring.yaml`)을 넣은 PR을 dev에 병합한 커밋부터 구축합니다.** 그 전의 코드는 장애를 알리지 않습니다. SES 이메일 전의 코드도 켜지기는 하지만 이메일을 보내지 못하고, **Google 로그인을 허용한 계정으로 제한하지 않습니다.** `ADMIN_HOSTS`가 들어오기 전의 커밋에는 관리자 주소와 마이그레이션 계정도 없어 쓸 수 없습니다.

`CommitSha`에 넣는 커밋은 아래에 모두 맞아야 합니다.

1. dev에 있고, 모니터링 PR의 병합 커밋이거나 그보다 뒤입니다. 처음 구축할 때는 **모니터링 PR의 병합 커밋**을 씁니다. PR 화면 아래의 `merged commit`에서 SHA를 복사합니다.
2. 그 PR의 자동 검사가 모두 통과했습니다. `Server deploy` 두 개도 포함합니다.
3. 이미 DB가 있으면, 그 DB에 마지막으로 배포한 커밋과 같습니다. 다르면 마이그레이션이 맞지 않아 설치가 실패할 수 있습니다.

로컬에서 확인하는 방법입니다. `git fetch`를 먼저 하고 `<SHA>`를 바꿔 실행합니다. 첫 줄에 파일 이름이, 둘째 줄에 `origin/dev`가 나와야 합니다.

```bash
git ls-tree --name-only <SHA> infra/aws/07-monitoring.yaml
git branch -r --contains <SHA>
```

STEP 4보다 오래된 커밋이면 서버 스택 생성이 실패하고, `up-deploy`도 거절합니다. 실제로 구축한 날짜와 SHA는 이 표에 적습니다. SHA는 공개해도 됩니다.

| 날짜 | 기준 커밋 | 상태 |
|---|---|---|
| | 모니터링 PR의 병합 커밋 | 아직 구축하지 않음 |

### 이메일을 넣기 전 버전에서 바꾸거나 되돌리기

아직 AWS에 만들지 않았으면 할 일이 없습니다. 이미 만든 서버는 **`02-server.yaml` 업데이트를 먼저, 배포를 나중에** 합니다. 순서를 바꾸면 새 버전이 설정을 읽지 못해 배포가 멈추고, 켜져 있던 버전은 그대로입니다.

| 상황 | 결과 |
|---|---|
| 스택만 업데이트하고 예전 버전을 다시 켬 | 켜짐. 이메일은 전처럼 보내지 않음 |
| 새 버전에서 예전 버전으로 `--rollback` | 켜짐. 이메일은 보내지 않음. **Google 로그인의 허용 목록도 없어짐** |

- 서버 권한에는 예전 버전이 읽는 `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`를 남겨 두었습니다. 이름 하나라도 권한이 없으면 AWS가 요청 전체를 거절해 예전 버전이 다시 켜지지 못하기 때문입니다. 값은 만들지 않습니다. 예전 버전으로 되돌릴 일이 없어지면 세 줄을 지웁니다.
- 587 포트는 예전 버전에서도 쓰이지 않았습니다. 발송을 켜는 `EMAIL_SENDER`를 읽지 않았기 때문입니다.
- **예전 버전으로 되돌리기 전에** Parameter Store의 `GOOGLE_CLIENT_ID`와 `GOOGLE_CLIENT_SECRET`을 지웁니다. 지우지 않으면 주소를 아는 사람이 자기 Google 계정으로 가입할 수 있습니다.

### STEP 3에서 STEP 4로 바꾸기

- **아직 AWS에 만들지 않았으면(지금 상태)**: 할 일이 없습니다. PR을 차례로 병합하고 위의 기준 커밋으로 처음부터 만듭니다.
- **STEP 3 커밋으로 서버를 이미 만들었으면**: `up-deploy`로 바꾸지 않습니다. STEP 4 버전은 그 서버에서 실행되지 않고, 이전 버전이 그대로 켜져 있습니다. 서버에는 데이터가 없으므로 다시 만듭니다.
  1. 서버 스택(`united-pilates-dev-server`)의 종료 방지를 끄고 지웁니다. 네트워크 스택과 Parameter Store는 그대로 둡니다.
  2. 최신 `02-server.yaml`과 기준 커밋으로 서버 스택을 다시 만듭니다. 서버의 AWS 권한도 바뀌므로 파일을 새로 올려야 합니다.
  3. `sudo up-deploy --status`가 `OK`이고, DB는 `NOT CHECKED`인지 봅니다.
  4. [DB](#db) 순서대로 DB 스택을 만듭니다.

### 접속해서 쓰는 명령

EC2에서 서버를 고르고 **Connect**, **Session Manager**로 접속합니다.

| 할 일 | 명령 |
|---|---|
| 상태 | `sudo up-deploy --status` |
| DB와 API 확인 | `sudo up-check` |
| 로그 | `sudo journalctl -u united-pilates -f` |
| 서버 실행 확인 | `curl http://localhost:8000/healthz` |
| 최신 dev로 바꾸기 | `sudo up-deploy dev` |
| 정한 커밋으로 바꾸기 | `sudo up-deploy 40자리_커밋_SHA` |
| 마이그레이션이 있는 버전으로 바꾸기 | `sudo up-deploy dev --migrate`. `pilates_migrate`의 비밀번호 입력 |
| 바로 전 버전으로 되돌리기 (DB는 그대로) | `sudo up-deploy --rollback` |
| Django 명령 | `sudo up-manage check` |
| 비밀 값을 바꾼 뒤 적용 | `sudo systemctl restart united-pilates` |

- 비밀이 아닌 설정은 [settings.env](server/settings.env)에 있습니다. Parameter Store에서는 [with_env.py](server/with_env.py)의 `ALLOWED`에 적은 이름만 읽고, 같은 이름이 있으면 그 값을 씁니다. 서버의 AWS 권한도 같은 이름만 허용합니다.
- 비밀 값은 서버의 디스크에 저장하지 않고, 켤 때마다 Parameter Store에서 읽습니다.
- `DJANGO_DEBUG`가 `False`가 아니면 서버가 켜지지 않습니다.
- 서버가 꺼지면 5초 뒤에 다시 켜지고, 재부팅해도 자동으로 켜집니다. 15분마다 만료된 세션, 오래된 로그인 실패 기록, 만료된 녹음을 지웁니다.
- 로그는 서버 디스크에 14일 동안 둡니다. 개인정보를 지운 내용은 CloudWatch에도 5분마다 보냅니다([모니터링](#보내는-로그)).
- 접근 로그에는 IP, 주소의 `?` 뒤, 쿠키, 브라우저 정보가 남지 않습니다. 형식이 잘못된 요청은 왔다는 것만 남습니다.
- `create_admin`처럼 비밀번호나 OTP 키가 화면에 나오는 명령은 Session Manager의 화면 기록(세션 로깅)이 꺼져 있는지 확인하고 실행합니다.

### 배포 방식

```text
/opt/united-pilates/
  repo.git               저장소
  releases/<커밋 SHA>/   버전마다 따로 만든 코드와 가상환경(.venv)
  current                지금 쓰는 버전을 가리키는 링크
  deploy.sh              up-deploy. 마지막으로 성공한 배포가 남긴 것
  switching              전환하는 동안에만 있는 파일
  deploys.log            배포 기록 (시각, 결과, 커밋 SHA, 요청한 이름)
```

1. 새 버전을 새 폴더에 준비하고, 설정과 코드를 읽어 봅니다. 여기서 실패하면 실행 중인 서버는 그대로입니다.
2. `current`를 바꾸고 서버를 다시 켭니다. 몇 초 동안 응답하지 않습니다.
3. `/healthz`의 응답이 정확히 200인지 보고, 이어서 `up-check`와 같은 확인(DB 연결, 마이그레이션, 실제 API)을 세 번까지 합니다. **둘 다 통과해야 배포가 끝납니다.** 하나라도 실패하거나 배포 중에 접속이 끊기면 이전 버전의 코드와 가상환경으로 돌아갑니다. 바뀐 DB를 이전 코드가 쓸 수 없으면 돌아가지 않고 [멈춥니다](#db가-바뀌어-되돌릴-수-없을-때).
4. 전환하는 중에 배포가 강제로 꺼지거나 서버가 재부팅되면 `switching` 파일이 남습니다. 서버가 이 파일을 보고 스스로 이전 버전으로 돌아갑니다. 기록에는 `interrupted`와 `restored`로 남습니다. 성공을 확정한 직후에 꺼졌다면 되돌리지 않고 기록만 마저 남깁니다.
5. 처음 설치에서도 같은 확인을 합니다. DB나 API가 실패하면 설치도 실패입니다. 돌아갈 버전이 없으므로 그 폴더와 `current`를 지웁니다. 원인을 고친 뒤 `sudo up-deploy`에 커밋 SHA를 붙여 다시 실행합니다.

- 배포는 한 번에 하나만 됩니다. 다른 배포가 진행 중이면 바로 거절합니다.
- 같은 커밋 SHA를 배포하면 같은 코드, 같은 패키지(`uv.lock`), 같은 Python([python-version](server/python-version))으로 만들어집니다. 버전마다 `RELEASE` 파일에 커밋 SHA와 Python, uv 버전을 남깁니다.
- 준비나 전환에 실패한 버전의 폴더는 바로 지웁니다. 강제로 꺼져 남은 폴더는 다음 배포를 시작할 때 지웁니다. 성공한 버전은 5개까지 남깁니다. 지운 버전도 커밋 SHA로 다시 만들 수 있습니다.
- 마이그레이션이 있는 버전은 `--migrate` 없이는 배포되지 않습니다. 아래 [코드 교체와 마이그레이션](#코드-교체와-마이그레이션)을 따릅니다.

### 자동 복구가 실패했을 때

`sudo up-deploy --status`의 첫 줄 `State`를 봅니다. 실제로 켜져 있는 프로그램, `current`, 마지막 성공 기록이 모두 같아야 `OK`입니다.

| State | 뜻 | 할 일 |
|---|---|---|
| `OK` | 정상 | 없음 |
| `DEPLOYING, or an interrupted deployment` | 배포 중이거나 끊긴 배포를 처리하는 중 | 1분 뒤 다시 확인 |
| `NOT RUNNING` | 서버가 꺼져 있음 | 로그 확인. 5초마다 다시 켜는 중일 수 있음 |
| `MISMATCH` | 켜진 버전과 기록이 다름 | `sudo up-deploy`에 원하는 커밋 SHA를 붙여 다시 배포 |
| `NEEDS ATTENTION` | 이전 버전으로 되돌리는 것도 실패함 | 아래 순서 |

DB가 바뀌어서 멈춘 것이면 화면에 `previous version cannot use the changed database`가 나옵니다. 아래 순서 대신 [DB가 바뀌어 되돌릴 수 없을 때](#db가-바뀌어-되돌릴-수-없을-때)를 따릅니다.

`NEEDS ATTENTION`이면 까닭, 돌아가야 할 버전, 실행할 명령이 화면에 나옵니다. `united-pilates-recover` 서비스도 `failed`로 남습니다.

1. `sudo journalctl -u united-pilates -n 50`으로 까닭을 봅니다. 이전 버전까지 켜지지 않으면 코드보다 설정(Parameter Store의 값, AWS 권한, 네트워크)이 원인일 때가 많습니다.
2. 원인을 고치고, 화면에 나온 `sudo up-deploy` 명령으로 이전 버전을 다시 배포합니다. 성공하면 이 상태가 풀립니다.
3. 그래도 켜지지 않으면 서버 스택을 지우고 같은 `CommitSha`로 다시 만듭니다. 서버에는 데이터가 없습니다. CloudFront를 만들었으면 [먼저 뗍니다](#서버를-다시-만들-때).

### 확인을 둘로 나눔

| 확인 | 보는 것 | 쓰는 곳 |
|---|---|---|
| `/healthz` | 서버 프로그램이 응답하는지. DB는 보지 않음 | 서버가 켜졌는지 판단 |
| `sudo up-check` | RDS 연결(`verify-full`), 마이그레이션, 회원·관리자 API가 Django에서 나뉘는지, 실제 API 2개의 상태 코드와 JSON 필드. 리다이렉트는 실패 | 배포를 끝내도 되는지 판단. 사람이 언제든 실행 |

`/healthz`가 DB를 보지 않으므로, DB가 잠깐 끊겨도 실행 중인 서버는 꺼지지 않습니다. RDS, CloudFront 주소, 동의 문구처럼 아직 만들지 않은 것은 `NOT CHECKED`로 나오고 실패로 세지 않습니다. `NOT CHECKED`가 있으면 그 항목은 확인된 것이 아닙니다. DB 주소가 있는데 연결되지 않거나, 마이그레이션이 남았거나, API가 오류를 내면 처음 설치라도 `FAILED`이고 배포는 실패합니다.

### 실제 AWS에서 확인할 것

설치, 배포, 되돌리기, 강제 종료는 [test_server.sh](server/test_server.sh)가, 마이그레이션과 DB 계정은 [test_database.sh](server/test_database.sh)가 PR에서 Ubuntu와 PostgreSQL 16으로 시험합니다. 아래는 AWS에서만 확인할 수 있는 항목입니다. 서버를 처음 만든 날 모두 확인합니다.

- [ ] ARM 확인: `uname -m`이 `aarch64`
- [ ] AWS CLI: `aws --version`이 나오고, 서버가 Parameter Store의 허용한 이름을 읽음
- [ ] 허용하지 않은 이름은 거절: `aws ssm get-parameters --region ap-southeast-2 --names /united-pilates/dev/db/MASTER_PASSWORD`가 `AccessDenied`. `MIGRATE_PASSWORD`도 같음
- [ ] SSM Agent: `systemctl is-active amazon-ssm-agent`가 `active`이고 Session Manager로 접속됨
- [ ] cfn-signal: `/opt/aws/bin/cfn-signal`이 있고 스택이 `CREATE_COMPLETE`가 됨
- [ ] ARM용 uv, Python, 모든 패키지가 설치됨: `sudo up-deploy --status`에 버전이 나옴
- [ ] `CommitSha`에 넣은 커밋이 설치되고 `sudo up-deploy --status`가 `OK`
- [ ] 전환하는 중에 재부팅해도 이전 버전으로 돌아감
- [ ] 강제 종료(`sudo systemctl kill -s KILL united-pilates`)와 재부팅 뒤에 다시 켜짐
- [ ] `sudo up-deploy dev`와 `sudo up-deploy --rollback`이 됨
- [ ] RDS를 만든 뒤 `sudo up-check`의 DB와 마이그레이션이 `OK`
- [ ] RDS의 기본 설정: 암호화, 비공개, 삭제 방지, 자동 백업 7일, 파라미터 그룹이 `in-sync`
- [ ] 관리 계정(`up_admin`)으로 `up-setup-db`가 됨. RDS의 관리 계정은 일반 PostgreSQL과 권한이 조금 다름
- [ ] 앱 계정은 `django_migrations`를 고치지 못함: `sudo up-check`의 `Migrations`가 `OK`
- [ ] 앱 계정은 표를 바꾸지 못함: `sudo up-manage migrate`로는 새 표를 만들 수 없고, `up-deploy --migrate`로만 됨
- [ ] 서버가 `verify-full`로 RDS에 연결됨. 인증서를 확인하지 않는 연결로 바꾸지 않음
- [ ] 마이그레이션이 있는 배포, 배포를 마친 뒤의 `up-check`, 강제 종료 뒤의 상태가 이 문서와 같음
- [ ] [백업에서 복원하기](#백업에서-복원하기)를 끝까지 해 봄. **새 DB의 비용이 나오므로 승인을 받고 하고**, 확인한 뒤 지움
- [ ] 복원한 DB에서도 앱 계정과 권한, 표, 데이터 수가 원래와 같음
- [ ] 복원에 걸린 시간과 잃은 데이터의 시간을 적음

설치에 실패하면 서버가 지워져 까닭을 볼 수 없습니다. 그때는 스택을 만들 때 **Preserve successfully provisioned resources**를 골라 다시 만들고, EC2의 **Get system log**에서 확인합니다.

## DB

PostgreSQL 16, `db.t4g.micro` 1대, 저장 공간 20GB입니다. 인터넷에서 접속할 수 없고 Django 서버만 접속합니다. **테스트 데이터만 넣습니다.** 팀원의 로컬 DB를 복사하지 않습니다.

### 만들기 전에

DB 계정은 세 개입니다.

| 계정 | 하는 일 | 비밀번호를 두는 곳 | 서버가 읽을 수 있음 |
|---|---|---|---|
| `up_admin` | RDS 관리. DB와 계정을 만들 때만 | `/united-pilates/dev/db/MASTER_PASSWORD` | 아니요 |
| `pilates_migrate` | DB의 주인. 마이그레이션할 때만 | `/united-pilates/dev/db/MIGRATE_PASSWORD` | 아니요. 배포하는 사람이 입력 |
| `pilates_app` | Django 서버. 데이터를 읽고 쓰기만 하고 표를 만들거나 바꾸거나 지울 수 없음. 마이그레이션 기록(`django_migrations`)은 읽기만 | `/united-pilates/dev/app/POSTGRES_PASSWORD` | 예 |

Parameter Store에 `MASTER_PASSWORD`와 `MIGRATE_PASSWORD`를 **SecureString**, KMS 키는 기본값으로 넣습니다. 각각 새로 만든 30자 이상의 서로 다른 값이고, `/`, `"`, `@`, 공백은 쓸 수 없습니다. 서버가 뚫려도 관리 계정과 마이그레이션 계정은 쓸 수 없습니다.

### 만든 뒤 한 번

Session Manager로 서버에 접속해 차례로 실행합니다.

```bash
sudo up-setup-db
sudo up-deploy dev --migrate
sudo up-manage create_test_data
sudo up-check
```

1. `up-setup-db`: `up_admin`과 `pilates_migrate`의 비밀번호를 차례로 물어봅니다. 입력해도 화면에 보이지 않습니다. DB `pilates_dev`, 챗봇 검색용 확장 `vector`, 계정 두 개, 테스트 데이터 권한 `dev_test_data`를 만듭니다. 다시 실행해도 데이터는 바뀌지 않습니다. DB 스택을 만든 뒤 바로 실행합니다.
2. `up-deploy dev --migrate`: 기존 마이그레이션으로 표를 만들고, 새 접속 주소를 읽도록 서버를 다시 켭니다.
3. `create_test_data`: 가짜 회원 2명과 테스트용 약관을 만들고 비밀번호를 한 번만 보여 줍니다. Session Manager의 세션 로깅이 꺼져 있을 때 실행합니다.
4. `up-check`: DB와 마이그레이션이 `OK`인지 봅니다. API는 [CloudFront](#cloudfront)를 만든 뒤에 확인됩니다.

**표를 만들기 전에 서버를 다시 만들어야 하면** DB 확인이 실패해 서버 스택도 만들어지지 않습니다. Parameter Store의 `/united-pilates/dev/app/POSTGRES_HOST`를 적어 두고 `db.invalid`로 바꿔 서버를 만든 다음, 원래 값으로 되돌리고 위 순서를 처음부터 합니다. 되돌리기 전에는 DB가 `NOT CHECKED`로 나옵니다.

`pilates_app`이나 `pilates_migrate`의 비밀번호를 바꿀 때는 Parameter Store의 값을 바꾸고 `sudo up-setup-db`, `sudo systemctl restart united-pilates`를 차례로 실행합니다.

### 코드 교체와 마이그레이션

코드를 되돌려도 **DB는 되돌리지 않습니다.** 그래서 이전 코드가 바뀐 DB를 쓸 수 있는지에 따라 방법이 다릅니다. 어느 쪽인지는 [check_migrations.py](server/check_migrations.py)가 정하고, 모르는 변경은 위험한 쪽으로 봅니다.

| 변경 | 이전 코드 | 배포 방법 | 배포에 실패하면 |
|---|---|---|---|
| 새 표, 색인 추가·삭제, 비워 둘 수 있거나 `db_default`가 있는 새 칸(중복을 막는 칸은 `db_default`가 없을 때만), 화면에 보이는 이름·선택지만 변경 | 그대로 동작 | `--migrate`. 서버를 켜 둔 채 적용 | 이전 코드로 자동 복구 |
| 칸·표 삭제, 이름 변경, 형식 변경, `NOT NULL`이나 **제약의 추가·삭제**, SQL·데이터 변경 | 멈추거나 틀리게 저장할 수 있음. 제약을 없애면 중복이나 잘못된 값이 저장될 수 있음 | 두 번에 나눠 배포. 나눌 수 없으면 확인한 뒤 `--migrate --reviewed`. **서버를 멈추고 적용** | 바뀐 것이 없으면 이전 코드로 복구. 하나라도 적용됐으면 멈춘 채로 둠 |

`--migrate`가 없으면 적용할 것만 보여 주고 멈춥니다. 비밀번호가 틀리면 서버를 멈추기 전에 끝납니다. 멈춰 있는 동안에는 재부팅해도 이전 코드가 켜지지 않습니다.

**두 번에 나누는 방법**: 먼저 새 칸을 추가하고 새 코드가 두 칸을 모두 다루게 배포합니다. 문제가 없으면 다음 배포에서 옛 칸을 지웁니다.

`--reviewed`는 확인을 건너뛰는 옵션이 아니라 **사람이 확인을 마쳤다는 표시**입니다. 붙이기 전에 아래를 모두 합니다.

1. `python manage.py sqlmigrate`로 실제 SQL을 읽습니다.
2. RDS 화면에서 스냅샷을 만들고 `Available`이 될 때까지 기다립니다.
3. 이전 코드가 새 DB에서 무엇을 못 하는지, 실패하면 어떻게 복구할지 PR에 적습니다.

**복구 기준**

| 상황 | 복구 |
|---|---|
| 이전 코드도 쓸 수 있는 마이그레이션이 실패 | 전환하지 않아 이전 버전이 계속 실행됨. 여러 개 중 앞의 것은 적용됐을 수 있으므로 `sudo up-check`로 확인하고, 고친 버전을 다시 배포 |
| 새 코드가 켜지지 않거나 DB·API 확인에 실패 | 이전 코드가 바뀐 DB를 쓸 수 있으면 자동 복구. 아니면 멈춤 |
| 위험한 마이그레이션이 실패하거나 강제로 꺼짐 | 끝나지 않은 마이그레이션은 PostgreSQL이 취소. 적용된 것이 없으면 이전 코드로 복구하고, 있으면 멈춤. `atomic = False`는 일부가 적용됐다고 보고 멈춤 |
| 되돌릴 때 DB에 연결되지 않음 | 위험한 마이그레이션 중이었으면 멈춤. 아니면 이전 코드로 복구 |
| 배포한 뒤에 문제를 발견 | `sudo up-deploy --rollback`. 이전 코드가 바뀐 DB에서 위험하면 거절 |
| 데이터가 잘못 바뀌거나 지워짐 | [백업에서 복원하기](#백업에서-복원하기) |

마이그레이션을 거꾸로 실행(`migrate 앱 이전번호`)해서 되돌리지 않습니다. 그 사이에 저장된 데이터가 지워질 수 있습니다. 고치는 마이그레이션을 새로 만듭니다. 운영의 배포 시간과 승인 방법은 따로 정합니다.

### DB가 바뀌어 되돌릴 수 없을 때

`sudo up-deploy --status`가 `NEEDS ATTENTION`이고 서버가 꺼져 있습니다. 이전 코드가 데이터를 틀리게 저장하지 않도록 일부러 멈춘 것입니다. `systemctl start`로 직접 켜지 않습니다. 셋 중 하나를 합니다.

1. **같은 버전 다시 배포**: 강제 종료나 잠깐의 오류였다면 화면에 나온 `sudo up-deploy 실패한_버전 --migrate --reviewed`를 실행합니다. 남은 마이그레이션부터 이어서 합니다.
2. **고친 버전 배포**: 코드가 문제면 고쳐서 병합하고 `sudo up-deploy dev --migrate`로 배포합니다. 가장 많이 쓰는 방법입니다.
3. **DB 복원**: 데이터가 잘못됐다면 배포 전에 만든 스냅샷으로 복원하고 이전 버전을 배포합니다. 스냅샷 뒤에 저장된 데이터는 없어집니다.

### 백업에서 복원하기

자동 백업(최근 7일 안의 원하는 시각, 보통 5분 전까지)이나 직접 만든 스냅샷을 씁니다. **지금 DB에 덮어쓸 수 없고 항상 새 DB가 만들어집니다.** 두 DB가 함께 있는 동안 비용이 두 배이므로 승인을 받고 시작합니다.

**중지와 외부 차단 → 복원 → 이력과 파일 확인 → 다시 연결 → 서버 안에서 검증 → 외부 열기 → 정리 재개** 순서를 지킵니다. 순서가 바뀌면 멀쩡한 녹음이 지워지거나, 철회해서 막은 녹음과 로그아웃한 로그인이 다시 열릴 수 있습니다. 배포(`up-deploy`)를 하는 중이면 끝난 뒤에 시작합니다.

1. **멈추고 외부 막기**: 먼저 서버와 정기 정리를 모두 멈춥니다. 재부팅해도 켜지지 않습니다. 정리가 돌고 있었으면 그것도 멈춥니다.

   ```bash
   sudo systemctl disable --now united-pilates united-pilates-cleanup.timer
   sudo systemctl stop united-pilates-cleanup
   systemctl is-active united-pilates united-pilates-cleanup.timer united-pilates-cleanup
   ```

   마지막 명령에 `active`나 `activating`이 하나도 없어야 합니다. `inactive`와 `failed`는 멈춘 것입니다.

   이어서 [외부 접근 막기](#외부-접근-막기)를 합니다. 뒤의 배포가 서버를 다시 켜도 회원과 관리자는 들어올 수 없습니다. **막힌 것을 확인하기 전에는 다음으로 가지 않습니다.**
2. **지금 상태 남기기**: 녹음 S3를 만들었으면 버킷의 연결을 끊습니다. DB가 고장 났어도 됩니다. 도중에 무엇이 다시 켜져도 서버를 거치는 녹음의 저장, 재생, 정리가 막혀 있습니다. **S3의 7일 규칙은 연결과 상관없이 계속 작동합니다.** [끊어도 멈추지 않는 것](#연결을-끊어도-멈추지-않는-것)을 먼저 봅니다.

   ```bash
   sudo up-manage clear_recordings --disconnect-db
   ```

   DB에 연결되면 [이력 보기](#이력-보기)로 복원할 시각 뒤의 철회와 탈퇴 요청을 적어 둡니다. 그다음 RDS에서 지금 DB의 스냅샷을 만들고 `Available`이 될 때까지 기다립니다.
3. **새 DB 만들기**: 되돌릴 시각을 알면 DB의 **Actions**, **Restore to point in time**을, 스냅샷이면 **Restore snapshot**을 누릅니다. 이름은 지금 DB의 이름 뒤에 `-restored`를 붙입니다. 고르지 않으면 AWS의 기본 설정이 들어가므로 아래를 모두 확인합니다.

   | 설정 | 값 |
   |---|---|
   | 크기, 저장 공간 | `db.t4g.micro`, gp3 20GB, Single-AZ, 가용 영역 `ap-southeast-2a` |
   | Subnet group | `03-database.yaml`이 만든 것. 지금 DB와 같음 |
   | Public access | `No` |
   | Security group | 네트워크 스택의 db 보안 그룹만. `default`는 뺌 |
   | Parameter group | `03-database.yaml`이 만든 것. 복원할 때 고를 수 없으면 만든 뒤 바꾸고 재부팅. 기본값이면 오류 로그에 입력값이 남을 수 있음 |
   | 암호화, 삭제 방지 | 켬 |
   | 자동 백업 | 7일 |

4. **주소 바꾸기**: 데이터를 확인하기 전에 이름부터 바꿉니다. 지금 DB의 이름 뒤에 `-old`를 붙이고, 새 DB에 원래 이름을 줍니다. 이름을 바꾸면 재부팅되고 새 주소는 약 10분 뒤에 됩니다. 원래 이름을 쓰면 접속 주소가 그대로라 Parameter Store와 스택을 고치지 않아도 됩니다.
5. **확인**: 서버에서 `sudo up-setup-db`를 실행해 비밀번호와 권한을 맞춥니다. 복원한 DB에는 그때의 비밀번호가 들어 있습니다.
6. **코드 맞추기**: 그 DB를 쓰던 버전을 `sudo up-deploy 커밋_SHA`로 배포합니다. `sudo up-deploy --status`가 `OK`인지, 데이터 수가 맞는지 봅니다. 마이그레이션이 더 필요하다고 나오면 버전을 잘못 고른 것입니다.
7. **다시 멈추기**: 배포가 서버와 정기 정리를 다시 켭니다. **바로 1번의 명령을 다시 실행합니다.** 외부 접근은 막은 채로 둡니다.
8. **확인하고 열기**: [DB를 복원한 뒤](#db를-복원한-뒤)를 끝까지 합니다. 외부 접근은 거기에서 검증을 마친 뒤에 엽니다. 녹음 S3가 없으면 파일 확인, 다시 연결, `check_recording_storage`만 건너뜁니다.
9. **예전 DB 지우기**: 문제가 없으면 `-old` DB의 삭제 방지를 끄고 지웁니다. 지울 때 마지막 스냅샷을 남깁니다. 지우기 전까지 비용이 나옵니다. **DB에 없는 녹음 파일의 처리를 정하기 전에는 지우지 않습니다.** 그 파일이 누구의 것인지는 예전 DB에만 있습니다.

이 순서는 AWS 문서로 확인했고 **실제 RDS에서는 아직 해 보지 않았습니다.** 특히 4번 뒤에 CloudFormation이 새 DB를 원래 DB로 보는지는 Change set과 Drift detection으로 확인해야 합니다. 확인할 목록은 [remaining.md](../../docs/handover/remaining.md#step-9에서-할-실제-aws-복원-검증)에 있습니다.

#### 외부 접근 막기

CloudFront에서 서버로 들어오는 규칙 하나를 뺍니다. 회원 사이트와 관리자 사이트가 함께 막히고, 서버 안의 확인 명령과 Session Manager는 그대로 됩니다. 사이트 주소는 바뀌지 않고 비용도 없습니다. 웹 스택을 만들기 전이면 원래 닫혀 있으므로 건너뜁니다.

1. 웹 스택의 `CloudFrontSecurityGroupId` 값을 적어 둡니다.
2. 지금 쓰는 `04-web.yaml` 그대로 웹 스택을 업데이트하면서 그 값만 비웁니다. `ConnectServer`는 `true`로 둡니다. 변경 목록에 `ServerFromCloudFront`의 `Remove`만 있어야 합니다.
3. `UPDATE_COMPLETE`가 되고 **Outputs**의 `ServerAccess`가 `closed`인지 봅니다.
4. [보안 그룹 확인](#보안-그룹-확인)의 두 번째 명령에 **아무 줄도 나오지 않아야** 합니다. 남아 있으면 스택 밖에서 넣은 규칙이므로 멈추고 까닭을 찾습니다.

막은 동안 화면 파일은 열리지만 API는 502나 504이고, 로그인할 수 없습니다. 스택 업데이트가 실패하면 규칙이 되돌아와 열려 있을 수 있으므로 진행하지 않습니다.

**다시 열기**: 같은 방법으로 적어 둔 값을 다시 넣습니다. 변경 목록에 `ServerFromCloudFront`의 `Add`만 있어야 합니다. [보안 그룹 확인](#보안-그룹-확인)의 두 번째 명령에 한 줄만 나오는지 봅니다.

### 테스트 데이터를 만들 수 있는 곳

공용 개발 서버도 `DJANGO_DEBUG=False`입니다. 아래가 모두 맞을 때만 테스트 회원과 가짜 기록을 만들 수 있습니다.

- 접속한 DB의 주소와 이름이 `TEST_DATA_HOST`, `TEST_DATA_DB`와 같음. 두 값은 `03-database.yaml`이 넣습니다.
- 앱 계정에 `dev_test_data` 권한이 있음. `up-setup-db`가 이 개발 DB에만 만듭니다.

운영에는 이 파일과 `up-setup-db`를 쓰지 않고, 두 값과 권한을 만들지 않습니다. 운영 RDS는 따로 만들고 개발 RDS와 계정, 비밀번호, Parameter Store 경로를 함께 쓰지 않습니다. 두 값이 있으면 `check --deploy`가 `accounts.W005`로 알립니다.

### 보존과 비용

- 자동 백업을 7일 동안 보관합니다. 7일은 개발용이고, 운영의 보관 기간은 따로 정합니다.
- 스택을 지우거나 DB가 새로 만들어지는 변경을 해도 이전 DB는 남고, **비용도 계속 나옵니다.** 다시 만들면 빈 DB가 하나 더 생깁니다.
- 삭제 방지가 켜져 있어 RDS 화면에서도 바로 지울 수 없습니다.
- 멈춰도 7일 뒤에 AWS가 자동으로 다시 켭니다. 저장 공간 비용은 멈춘 동안에도 나옵니다.
- CPU를 오래 많이 쓰면 요금이 더 나오고, 끌 수 없습니다. RDS 화면의 `CPUUtilization`이 계속 10%를 넘는지 봅니다.

## CloudFront

인터넷에서 서버로 들어오는 길은 CloudFront 하나뿐입니다. 회원 사이트와 관리자 사이트의 주소가 따로 있습니다.

| 주소 | 회원 사이트 | 관리자 사이트 |
|---|---|---|
| `/api/*` | Django. `/api/v1/admin`은 404 | Django. `/api/v1/admin/`과 `/api/v1/auth/csrf`만 되고 나머지는 404 |
| `/healthz` | Django | 화면 파일로 처리 |
| 나머지 | S3의 `member/` | S3의 `admin/` |

- API는 저장(캐시)하지 않고 쿠키, 헤더, `?` 뒤를 모두 서버로 보냅니다. 오류도 저장하거나 바꾸지 않습니다.
- API는 HTTPS만 받습니다. 화면은 HTTP로 열면 HTTPS로 이동합니다.
- CloudFront가 `X-Forwarded-Proto: https`를 넣고 실제 접속 IP를 `X-Forwarded-For`의 맨 뒤에 붙입니다. 서버 앞의 프록시는 CloudFront 하나이므로 `TRUSTED_PROXY_COUNT=1`이 맞습니다.
- 화면을 [배포](#화면-배포)하기 전에는 화면 주소가 403입니다.

### 회원과 관리자 API를 두 곳에서 막음

| 막는 곳 | 규칙 | 확인하는 명령 |
|---|---|---|
| CloudFront 함수 (`04-web.yaml`) | 서버에 오기 전에 404 | `check_web.py`. 두 곳을 거친 결과를 봄 |
| Django ([sites.py](../../backend/config/sites.py)) | CloudFront의 설정이 틀리거나 빠져도 같은 404 | `sudo up-check`의 `Member and admin`. CloudFront를 거치지 않고 봄 |

- 두 사이트가 함께 쓰는 API는 `/api/v1/auth/csrf` 하나입니다. 늘리면 두 파일을 함께 고칩니다.
- `up-check`는 `manage.py check --deploy --tag sites`로 주소만 따로 봅니다. Google이나 이메일을 아직 연결하지 않아도 됩니다. `FAILED`이면 배포도 실패하고 이전 버전으로 돌아갑니다.

  | 두 주소의 상태 | `Member and admin` |
  |---|---|
  | 둘 다 없고 `SITES_READY`도 없음 (CloudFront를 만들기 전) | `NOT CHECKED` |
  | 둘 다 없는데 `SITES_READY`가 있음 (만든 뒤에 사라짐) | `FAILED` |
  | 하나만 없음, 도메인이 아닌 값이 있음, 두 목록이 겹침 | `FAILED` |
  | 검사 명령이 오류나 시간 초과로 끝나지 않음 | `FAILED` |

- `SITES_READY`는 스택이 두 주소를 넣은 뒤에 만드는 표시입니다. 직접 만들거나 지우지 않습니다. 웹 스택을 지우면 함께 없어지고 다시 "만들기 전"이 됩니다.
- 주소를 바꿀 때는 두 값을 함께 바꾸고 서버를 다시 켭니다.

### 만들고 여는 순서

서버와 DB를 먼저 만들고 `sudo up-check`의 DB와 마이그레이션이 `OK`인지 봅니다.

1. `04-web.yaml`로 스택을 만듭니다. 값은 바꾸지 않습니다. 15분 넘게 걸릴 수 있습니다. 이때는 서버가 아직 아무 요청도 받지 않습니다.
2. 아래 [보안 그룹 확인](#보안-그룹-확인)의 첫 번째 명령으로 AWS가 만든 보안 그룹의 번호를 찾습니다.
3. 같은 파일로 스택을 업데이트하면서 그 번호를 `CloudFrontSecurityGroupId`에 넣습니다. 변경 목록에 `ServerFromCloudFront`의 `Add`만 있어야 합니다. 이제 이 CloudFront에서 오는 요청만 서버에 들어갑니다. [보안 그룹 확인](#보안-그룹-확인)의 두 번째 명령으로 확인합니다.
4. 서버에서 `sudo systemctl restart united-pilates`를 실행합니다. 스택이 Parameter Store에 넣은 `ALLOWED_HOSTS`(회원 주소)와 `ADMIN_HOSTS`(관리자 주소)를 읽습니다. 이어서 `sudo up-check`를 실행하면 `Member and admin`과 API까지 확인됩니다.
5. 스택의 **Outputs**에서 `MemberAddress`와 `AdminAddress`를 보고, 내 컴퓨터에서 실행합니다. 주소는 `https://` 없이 적고, 버킷은 `WebFilesBucket`의 값을 적습니다.

   ```powershell
   uv run python infra/aws/check_web.py 회원_주소 관리자_주소 버킷
   ```

   마지막 줄 `RESULT`가 결론입니다. 데이터는 바뀌지 않습니다.

   | RESULT | 뜻 | 종료 코드 |
   |---|---|---|
   | `ALL CHECKS PASSED` | 모두 확인했고 모두 통과. **이것만 성공** | 0 |
   | `INCOMPLETE` | 틀린 것은 없지만 `NOT CHECKED`가 있음. 성공이 아님. 준비한 뒤 다시 실행 | 2 |
   | `FAILED` | 하나 이상 틀림 | 1 |

   약관 문구를 넣지 않았거나 화면을 배포하지 않았으면 그 항목이 `NOT CHECKED`이고 결론은 `INCOMPLETE`입니다. 버킷을 적지 않아도 마찬가지입니다.
6. [화면 배포](#화면-배포)를 하고 5번을 다시 실행합니다.

`ALLOWED_HOSTS`, `ADMIN_HOSTS`, `GOOGLE_CALLBACK_URL`, `SITES_READY`는 스택이 만들므로 Parameter Store에 직접 만들지 않습니다. 이미 있으면 스택 생성이 실패합니다.

### 보안 그룹 확인

서버를 여는 보안 그룹은 **이름과 VPC가 모두 맞아야** 합니다. 이름만 보고 고르거나 다른 그룹의 번호를 넣으면 CloudFront가 서버에 연결하지 못하거나 엉뚱한 곳에 서버가 열립니다. 명령은 CloudShell에서 실행하고, 읽기만 합니다.

**번호를 넣기 전**: 네트워크 스택이 만든 VPC 안에서 이름이 `CloudFront-VPCOrigins-Service-SG`로 시작하는 그룹만 찾습니다.

```bash
export AWS_DEFAULT_REGION=ap-southeast-2
VPC=$(aws cloudformation list-exports --output text --query "Exports[?Name=='united-pilates-dev-vpc'].Value")
echo "VPC: ${VPC:-not found}"
aws ec2 describe-security-groups --output text \
  --filters "Name=vpc-id,Values=${VPC:-none}" "Name=group-name,Values=CloudFront-VPCOrigins-Service-SG*" \
  --query "SecurityGroups[].[GroupId,GroupName,VpcId]"
```

| 결과 | 할 일 |
|---|---|
| 정확히 한 줄이고, 마지막 칸이 첫 줄의 `VPC`와 같음 | 그 줄의 `sg-` 번호를 넣음 |
| `not found` | 네트워크 스택이 없거나 리전이 다름. 멈추고 확인 |
| 아무 줄도 없음 | VPC origin이 아직 없음. 스택이 `CREATE_COMPLETE`인지 확인. 직접 만들지 않음 |
| 두 줄 이상 | 넣지 않고 멈춤. 누가 만든 그룹인지 확인 |

**번호를 넣은 뒤**: 서버의 보안 그룹에 들어오는 규칙을 모두 봅니다.

```bash
APP=$(aws cloudformation list-exports --output text --query "Exports[?Name=='united-pilates-dev-app-sg'].Value")
aws ec2 describe-security-group-rules --output text --filters "Name=group-id,Values=${APP:-none}" \
  --query "SecurityGroupRules[?!IsEgress].[IpProtocol,FromPort,ToPort,ReferencedGroupInfo.GroupId,CidrIpv4,CidrIpv6,PrefixListId]"
```

`tcp 8000 8000`과 위에서 넣은 `sg-` 번호가 있는 **한 줄만** 나오고 나머지는 `None`이어야 합니다. 다르면 스택의 `CloudFrontSecurityGroupId`를 비워 서버를 닫고 까닭을 찾습니다.

### 서버를 다시 만들 때

AWS는 CloudFront가 쓰는 서버를 지우거나 바꾸지 못하게 합니다. 서버 스택을 지우기 전에 먼저 뗍니다. **사이트 주소는 바뀌지 않습니다.**

1. **기록**: 서버에서 `sudo up-deploy --status`로 지금 커밋 SHA를 적어 둡니다. 서버 스택의 `ImageId`와 웹 스택의 `CloudFrontSecurityGroupId`도 적습니다.
2. **떼기**: `04-web.yaml` 스택을 업데이트해 `ConnectServer`를 `false`로 바꾸고 `CloudFrontSecurityGroupId`를 비웁니다. `UPDATE_COMPLETE`가 되고 API가 403이면 떨어진 것입니다. 그 전에는 서버를 지우지 않습니다.
3. **교체**: 서버 스택의 종료 방지를 끄고 지운 뒤, 적어 둔 커밋 SHA로 다시 만듭니다. `sudo up-check`의 DB와 마이그레이션이 `OK`인지 봅니다.
4. **붙이기**: `ConnectServer`를 `true`로 바꿉니다.
5. **열기**: [만들고 여는 순서](#만들고-여는-순서)의 2번부터 5번까지 다시 합니다. 보안 그룹의 번호는 바뀌었을 수 있으므로 적어 둔 값을 쓰지 않고 다시 확인합니다.

### 떼기나 붙이기가 실패했을 때

먼저 웹 스택의 **상태**와 **Events**의 첫 번째 빨간 줄을 봅니다. 어느 경우에도 DB와 두 사이트의 주소는 그대로입니다. **웹 스택은 지우지 않습니다.** 지우면 주소가 바뀝니다.

| 상황 | 지금 상태 | 복구 |
|---|---|---|
| 떼기가 실패하고 `UPDATE_ROLLBACK_COMPLETE` | 떼기 전과 같음. 서버가 계속 연결됨 | 원인을 고치고 다시 뗌. 서버는 아직 지우지 않음 |
| 붙이기가 실패하고 `UPDATE_ROLLBACK_COMPLETE` | 뗀 상태로 돌아감. API는 403 | 서버 스택이 `CREATE_COMPLETE`이고 EC2가 실행 중인지 본 뒤 다시 붙임 |
| `UPDATE_ROLLBACK_FAILED` | 되돌리다가 멈춤. 업데이트할 수 없음 | 원인을 고치고 **Stack actions**, **Continue update rollback**. 건너뛰기(skip)는 실제와 스택이 달라지므로 마지막에만 쓰고, 쓰기 전에 어떤 리소스인지 적어 둠 |
| `UPDATE_COMPLETE`인데 Events에 `DELETE_FAILED`가 있음 | 떨어졌지만 예전 연결이나 규칙이 남음. 스택은 더 관리하지 않음 | CloudFront의 **VPC origins**에서 예전 서버 번호가 이름에 있는 것을 지움. 서버 보안 그룹에 남은 규칙도 지움. 이름이 서버마다 달라 새 서버를 붙이는 데는 걸리지 않음 |
| 서버 스택을 지울 때 export를 쓰고 있다고 거절됨 | 아직 떨어지지 않음 | 웹 스택의 `ConnectServer`가 `false`이고 `UPDATE_COMPLETE`인지 확인 |
| 새 서버 스택이 실패 | 이전 서버는 없음. API는 403. DB는 그대로 | 실패한 스택을 지우고 적어 둔 커밋 SHA와 `ImageId`로 다시 만듦. 그때까지 `ConnectServer`는 `false`로 둠 |
| 붙였는데 API가 502나 504 | CloudFront가 서버에 닿지 못함 | 서버에서 `curl http://localhost:8000/healthz`. 정상이면 [보안 그룹 확인](#보안-그룹-확인)을 다시 하고 번호를 고침 |
| 붙였는데 API가 400 | 서버가 사이트 주소를 모름 | `sudo systemctl restart united-pilates`로 `ALLOWED_HOSTS`와 `ADMIN_HOSTS`를 다시 읽음 |

복구가 끝나면 `check_web.py`가 `ALL CHECKS PASSED`인지 봅니다. 상태의 뜻은 [되돌리기 계속하기](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-updating-stacks-continueupdaterollback.html)와 [남은 리소스](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-updating-stacks-monitor-stack.html)의 AWS 문서로 확인했고, **실제 AWS에서는 아직 해 보지 않았습니다.**

다시 만들어도 연결되지 않아 웹 스택까지 지워야 하면 먼저 팀에 알립니다. 두 사이트의 주소가 바뀌고, 화면 파일을 다시 올려야 하고, Google 로그인을 연결했다면 콜백 주소도 고쳐야 합니다.

### 실제 AWS에서 확인할 CloudFront 항목

`check_web.py`는 로그인하지 않습니다. 로그인이 필요한 항목은 `check_login.py`로 확인합니다. **테스트 회원과 시험용 관리자만 씁니다.**

준비: 테스트 회원의 비밀번호(`create_test_data`가 한 번 보여 준 값), Parameter Store의 `OTP_ENCRYPTION_KEYS`, `sudo up-manage create_admin`으로 만든 시험용 관리자와 인증 앱. 확인이 끝나면 `sudo up-manage revoke_admin`으로 권한을 뺍니다.

```powershell
uv run python infra/aws/check_login.py 회원_주소 관리자_주소
```

비밀번호와 OTP는 물어볼 때 입력하고 저장하지 않습니다. 마지막 확인이 일부러 로그인에 실패하므로, 끝난 뒤 1분 동안 같은 인터넷 주소(사무실 전체일 수 있음)에서 로그인할 수 없습니다.

| 확인할 것 | 명령의 항목 | 통과 기준 |
|---|---|---|
| 회원 간 캐시 격리 | `Member cache` | 비로그인, 회원 1, 회원 2가 같은 주소를 번갈아 5번 불러도 늘 자기 정보만 나옴. 비로그인은 401. `X-Cache`에 `Hit`가 없음 |
| 관리자 OTP | `Admin OTP` | 비밀번호만으로는 403 `OTP_REQUIRED`. 틀린 번호와 이미 쓴 번호는 401. 맞는 새 번호만 통과 |
| 세션 분리 | `Separate sessions` | 회원 쿠키로 관리자 API를, 관리자 쿠키로 회원 API를 부르면 이름을 바꿔 보내도 401. 원래 로그인은 끊기지 않고, 한쪽이 로그아웃해도 다른 쪽은 그대로 |
| IP 위조 방지 | `Stored IP` | `X-Forwarded-For`를 지어내도 서버에는 이 컴퓨터의 실제 공인 IP가 저장됨. 서버에서 읽은 값을 직접 입력 |
| IP 위조 방지 | `IP limit` | 요청마다 IP를 다르게 지어내도 한 IP로 세어 429로 막힘 |

- [ ] `check_web.py`가 `ALL CHECKS PASSED`
- [ ] `sudo up-check`의 `Member and admin`이 `OK`이고, Parameter Store에 `SITES_READY`가 있음
- [ ] `check_login.py`가 `ALL CHECKS PASSED`
- [ ] [보안 그룹 확인](#보안-그룹-확인)의 두 명령이 기준에 맞고, EC2에 공인 IP가 없음
- [ ] 서버를 떼고 다시 붙여도 두 사이트의 주소가 그대로이고, 위 두 명령이 다시 통과함

### 비용과 운영 전에 바꿀 것

- 전송량 1TB와 요청 1,000만 번, 함수 실행 200만 번까지 매달 무료입니다. 함수는 API와 화면 주소의 요청마다 한 번씩 실행되고, `/assets/` 파일에는 실행되지 않습니다. 넘으면 호주 기준 1GB에 약 0.114달러입니다. VPC origin의 별도 요금은 요금표에 없습니다. 화면용 S3는 쓴 만큼 나오지만 몇 MB라서 거의 없습니다. [CloudFront 요금](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/)
- 방화벽(AWS WAF)과 접근 로그는 켜지 않았습니다. WAF는 유료이고, 접근 로그에는 접속한 사람의 IP가 남습니다. 장애는 [모니터링](#모니터링)이 공개 주소로 직접 접속해 확인합니다.
- CloudFront와 서버 사이는 AWS 내부망의 HTTP입니다. 개발 환경과 합성 데이터에만 허용한 예외이고, 운영은 HTTPS로 따로 만듭니다.
- 기본 주소(`*.cloudfront.net`)는 오래된 TLS 1.0 접속도 받고, 이 설정을 바꿀 수 없습니다. 운영에서는 도메인과 인증서를 연결하고 TLS 1.2 이상만 받게 합니다.

## 화면 배포

회원 화면과 관리자 화면을 `deploy_web.py`로 **따로** 배포합니다. 다른 사이트는 바뀌지 않습니다.

### 배포하기

AWS 화면 위쪽의 **CloudShell**에서 실행합니다. `aws`, `git`, `npm`이 들어 있고 로그인도 되어 있습니다. 처음 한 번만 저장소를 받습니다.

```bash
git clone https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN36-FINAL-3TEAM.git
cd SKN36-FINAL-3TEAM
```

먼저 그 커밋의 서버를 `up-deploy`로 배포하고, 이어서 화면을 배포합니다. 화면이 부르는 API가 서버에 먼저 있어야 합니다. `<SHA>`에는 dev에 병합된 커밋의 40자리 SHA를 넣습니다.

```bash
git pull origin dev
python3 infra/aws/deploy_web.py member <SHA>
python3 infra/aws/deploy_web.py admin <SHA>
```

마지막 줄이 `DONE`이면 성공입니다. 아니면 [결과 읽기](#결과-읽기)를 봅니다. `AWS CLI is too old`가 나오면 AWS CLI를 최신으로 바꿉니다. `npm`이 Node.js 버전이 맞지 않는다고 멈추면, Node.js와 AWS CLI를 설치하고 로그인한 컴퓨터에서 같은 명령을 실행합니다.

### 배포할 때 하는 일

| 순서 | 하는 일 | 실패하면 |
|---|---|---|
| 1 | 그 커밋의 파일만 새 폴더에 꺼내 빌드. 고치던 코드, 내 컴퓨터의 `.env`, `VITE_` 값은 들어가지 않음 | 멈춤. 사이트는 그대로 |
| 2 | 빌드 결과에 Mock, `/dev` 화면, 모르는 종류의 파일이 있는지 검사 | 멈춤. 사이트는 그대로 |
| 3 | `/assets/` 파일을 S3에 없을 때만 올림. 이미 있으면 SHA-256을 비교 | 내용이 다르면 멈춤. 덮어쓰지 않음. 사이트는 그대로 |
| 4 | 이 버전의 `index.html`, 커밋 SHA, 모든 파일의 SHA-256을 `releases/`에 저장하고, S3의 파일을 다시 내려받아 비교 | 멈춤. 사이트는 그대로 |
| 5 | 이 사이트를 잠그고 이력에 `running`으로 적음. 다른 배포나 되돌리기가 하는 중이면 멈춤 | 멈춤. 사이트는 그대로 |
| 6 | `index.html`을 바꿈. 이때 새 화면으로 바뀜 | 이전 버전으로 되돌림. 처음 배포면 `index.html`을 지움 |
| 7 | 사이트 주소에서 새 버전, SHA-256, 새로고침, 저장 시간, 보안 헤더, 교차 접근, S3 직접 접근을 확인 | 되돌리고, 되돌린 화면도 똑같이 확인 |
| 8 | 이력에 결과를 저장하고, 저장한 뒤에 잠금을 풂 | 3번 해 보고 잠금을 남김 |

회원 사이트와 관리자 사이트는 잠금이 따로라서 동시에 배포할 수 있습니다.

바꾸는 파일은 `index.html` 하나뿐이라 서로 다른 버전의 파일이 섞이지 않습니다. `favicon.svg`도 배포할 때 이름에 해시를 넣어 `/assets/`로 옮깁니다. 그래서 `public/`에 새로 넣은 파일은 `index.html`에서만 쓸 수 있습니다. 코드에서 쓸 파일은 `import`로 불러옵니다.

이전 `/assets/` 파일은 지우지 않습니다. 이름에 해시가 있어 겹치지 않고, 열려 있는 이전 화면이 계속 쓰며, 되돌릴 때도 필요합니다. 배포할 때마다 약 0.5MB씩 늘어납니다.

### 결과 읽기

| 마지막 줄 | 이력 | 뜻 | 할 일 |
|---|---|---|---|
| `DONE` | `done` | 새 버전이 올라갔고 확인도 통과함 | 없음 |
| `STOPPED: member is ... This was checked` | `failed` | 이전 버전으로 되돌렸고, 그 화면이 정상인 것까지 확인함 | 위에 나온 까닭을 고치고 다시 배포 |
| `BROKEN` (종료 코드 3) | `broken` | 되돌렸지만 그 화면도 정상이 아님. **정상 복구가 아님** | 아래 [화면이 정상이 아닐 때](#화면이-정상이-아닐-때) |
| `STOPPED: not finished ... is locked` | `running` | 끝내지 못했고 잠금이 남음 | [도중에 꺼졌을 때](#도중에-꺼졌을-때) |
| 그 밖의 `STOPPED` | 없음 | 아무것도 바꾸지 않음 | 나온 까닭을 봄 |

### 화면이 정상이 아닐 때

`--history`의 `BROKEN` 줄에 까닭이 남습니다. 잠금은 풀려 있으므로 바로 고칠 수 있습니다.

- `missing or different files in S3`: S3의 파일이 없거나 배포한 것과 다릅니다. 함께 나온 `aws s3 rm` 명령으로 그 파일만 지우고, 적혀 있는 커밋을 다시 배포하면 새로 올라갑니다. 정상인 다른 버전으로 `--rollback`해도 됩니다. 배포를 시작할 때 이 말이 나오며 멈춰도 같습니다. 파일이 손상된 것이 아니라면 지우지 말고, 이름이 같은데 내용이 다른 까닭부터 찾습니다.
- 그 밖의 말: 파일은 맞지만 사이트 주소로 열었을 때 틀린 것입니다. CloudFront나 `04-web.yaml`의 문제를 고친 뒤 `--rollback <지금 버전>`을 실행하면 같은 버전을 다시 확인합니다.

### 이력과 되돌리기

```bash
python3 infra/aws/deploy_web.py member --history
python3 infra/aws/deploy_web.py member --rollback <버전>
```

- 첫 줄 `NOW`가 지금 버전이고 그 아래가 최근 이력 20개입니다. 버전은 `배포한 시각(UTC)-커밋 SHA 앞 12자리-임의의 8자리`이고, 이력에도 따로 고유 ID가 있어 같은 순간에 배포해도 겹치지 않습니다.
- 되돌릴 때는 다시 빌드하지 않습니다. 저장해 둔 파일의 SHA-256이 모두 맞을 때만 바꾸고 같은 확인을 합니다.
- 화면만 되돌아갑니다. 서버와 DB는 그대로이므로, 이전 화면이 지금 API와 맞는지 먼저 봅니다.
- `WARNING`이 나오면 이력에 없는 방법으로 S3를 바꾼 것입니다. 쓰려는 버전을 `--rollback`으로 다시 올리면 파일과 이력이 맞습니다.

### 도중에 꺼졌을 때

컴퓨터가 꺼지거나 네트워크가 끊겨 배포가 끝나지 못하면 잠금이 남고, 다음 배포와 되돌리기는 `another deploy ... is running`으로 멈춥니다. 시간이 지나도 저절로 풀리지 않습니다.

1. `--history`를 실행합니다. `UNFINISHED` 줄에 언제 시작한 배포인지와 정리할 명령이 나옵니다.
2. **그 배포를 하던 창이 닫혔는지 확인합니다.** 다른 사람이 하던 배포면 그 사람에게 묻습니다. 아직 열려 있으면 `Ctrl+C`로 멈춥니다. 스스로 되돌리고 잠금도 풉니다.
3. 나온 명령을 실행합니다. `<ID>`는 그 배포의 고유 ID입니다.

```bash
python3 infra/aws/deploy_web.py member --recover <ID>
```

| 꺼진 때 | 정리한 결과 |
|---|---|
| 새 화면으로 바뀌기 전 | 이전 버전 그대로인 것을 확인하고 `failed`로 기록 |
| 바뀐 뒤 | 파일과 화면을 확인해 통과하면 `done`으로 기록. 아니면 되돌리고 `failed`나 `broken`으로 기록 |
| 결과를 저장하지 못함 | 위와 같음. 실제로 올라가 있는 버전을 기록 |

- 배포는 15초마다 S3에 신호를 남깁니다. `--recover`는 60초 동안 지켜보고, 신호가 오면 `still running`으로 거절합니다. 오래 걸리는 배포도 건드리지 않습니다.
- 컴퓨터가 잠자기였거나 네트워크만 끊겨 신호가 없었더라도 안전합니다. `--recover`가 `index.html`과 이력의 ETag를 바꾸므로, 멈췄던 배포가 나중에 다시 움직이면 S3가 쓰기를 거절하고 그 배포는 `--recover took over`로 끝납니다.
- `locks/`와 `history/`의 파일을 손으로 지우거나 고치지 않습니다. 위의 보호가 사라집니다.
- 첫 배포가 멈췄다가 다시 움직인 경우에만 `This site is not ready yet.`이라는 빈 화면이 남을 수 있습니다. 다음 배포가 바꿉니다.

### 화면 주소, 캐시, 보안 헤더

`/api/*`와 `/healthz`의 설정은 바꾸지 않았습니다. 아래는 화면 파일에만 적용됩니다.

| 항목 | 내용 |
|---|---|
| 바로 접속, 새로고침 | `/my`처럼 파일이 아닌 주소는 CloudFront 함수가 `index.html`을 줌. 없는 `/assets/` 파일과 API 주소는 오류 그대로 |
| 오류 | `CustomErrorResponses`로 오류를 화면으로 바꾸지 않음. 바꾸면 API의 403, 404까지 HTML이 됨 |
| `/assets/*` 캐시 | 브라우저와 CloudFront 모두 1년(`immutable`). 내용이 바뀌면 이름도 바뀜 |
| `index.html` 캐시 | `no-cache`이고 CloudFront의 최소 저장 시간(TTL)도 0초(`ScreenCache`). 쓸 때마다 새것인지 확인하므로 캐시를 따로 비우지 않음 |
| HSTS | 3600초. Django와 같음 |
| CSP | 우리 사이트의 코드만 실행. 다른 사이트의 화면 안에 넣을 수 없음 |
| 마이크 | 회원 사이트만 허용. 카메라와 위치는 모두 막음 |

CSP에서 예외로 허용한 것과 까닭:

| 사이트 | 허용 | 까닭 |
|---|---|---|
| 회원 | `form-action`에 `accounts.google.com` | Google 로그인은 폼으로 시작하고, Chrome과 Safari는 옮겨 간 주소까지 확인함 |
| 회원 | 영상과 소리의 `https:`, `http:` | 콘텐츠 영상과 자막은 관리자가 외부 주소를 넣음. `http://`는 `https://`로 바꿔 읽으므로, 그 서버가 HTTPS를 지원해야 재생됨 |
| 회원 | 영상과 소리의 `blob:` | 방금 녹음한 소리를 서버에 보내기 전에 들을 때 필요함 |
| 둘 다 | 그림의 `data:` | 작은 SVG는 빌드할 때 파일 안에 들어감 |

화면에 아래 기능을 추가하면 `04-web.yaml`의 CSP도 함께 봅니다. `npm run dev`에는 CSP가 없어서 배포한 뒤에야 막힌 것이 보입니다.

- 외부 API, 글꼴, 그림, 다른 사이트의 화면(YouTube 등)을 직접 불러오기
- 녹음을 변환하는 AudioWorklet이나 Worker. `blob:`이나 `data:` 주소로 만들면 막히므로 `/assets/`의 파일로 둡니다. 작은 파일은 빌드할 때 `data:`로 바뀔 수 있습니다.

### 실제 AWS에서 확인할 것

자동 테스트와 흉내 낸 CloudFront·S3에서만 확인했습니다. **실제 AWS에서는 아직 해 보지 않았습니다.**

- [ ] 두 사이트를 배포한 뒤 `check_web.py`에 버킷 이름까지 넣어 `ALL CHECKS PASSED`
- [ ] 화면을 연 채로 새로 배포해도 열린 화면이 깨지지 않고, 새로고침하면 새 화면이 나옴
- [ ] `--rollback` 뒤 이전 화면이 나오고 `--history`에 남음
- [ ] 배포하는 동안 같은 사이트를 다른 창에서 배포하면 멈추고, 배포 창을 강제로 닫은 뒤 `--recover`로 정리됨. 배포하는 중에는 `--recover`가 거절됨
- [ ] Chrome, Safari, Firefox의 개발자 도구에 CSP 오류가 없음
- [ ] 콘텐츠 영상과 자막이 재생됨. 녹음은 [녹음](#실제-aws에서-확인할-녹음-항목), Google 로그인과 이메일은 [여기](#실제-aws와-google에서-확인할-항목)의 목록으로 확인

## 녹음

회원의 녹음을 두는 비공개 S3입니다. Django 서버만 읽고 쓰고, 화면은 S3에 직접 연결하지 않습니다. **테스트 회원의 테스트 녹음만 넣습니다.** 보관과 재생의 기준은 [security.md](../../docs/policies/security.md) 5장에 있습니다.

| 버킷 안의 위치 | 내용 | 지우는 때 |
|---|---|---|
| `temp/` | Feedback only를 고른 녹음 | 분석이 완료되면 바로. 보류·실패하면 24시간 뒤. 정리를 멈추거나 DB와 연결을 끊어도 7일 뒤 S3가 지움 |
| `saving/` | Save를 고른 녹음. 평가가 완료될 때까지 둠 | 완료되면 `original/`로 옮김. 보류·실패하면 24시간 뒤. **S3가 저절로 지우지 않음** |
| `original/` | 회원이 Save를 고르고 평가가 완료된 녹음 | 정하지 않음. 자동으로 지우지 않음 |
| `database.json` | 이 버킷을 쓰는 DB의 표시. 회원 정보는 없음 | 지우지 않음 |

### 이렇게 만든 이유

| 선택 | 이유 |
|---|---|
| S3의 임시 URL 대신 서버가 소리를 보냄 | 임시 URL은 취소할 수 없음. 서버를 거치면 철회, 로그아웃, 탈퇴 뒤에 이미 받은 주소도 바로 막힘 |
| 버전 관리 끔, 백업 없음 | 지운 녹음이 남지 않게 함. 대신 잘못 지우면 되살릴 수 없음 |
| 같은 이름이면 덮어쓰지 않고 거절 | 동시에 저장해도 기존 녹음이 사라지지 않음 |
| Save를 고른 녹음은 처음부터 `saving/`에 둠 | 옮기는 일이 오래 실패하거나 분석이 멈춰도 7일 규칙에 지워지지 않음 |
| 옮길 때 복사를 확인하고 DB를 바꾼 뒤 임시 파일을 지움 | 어디에서 멈춰도 녹음이 한 곳에는 남음 |
| `database.json`과 지금 DB를 비교 | DB를 복원하거나 잘못 연결하면 멀쩡한 녹음이 지워지거나, 철회해서 막은 녹음이 다시 열릴 수 있음. 다르면 저장, 재생, 정리를 모두 멈춤 |
| 읽기, 쓰기, 삭제는 VPC endpoint로만 | 서버 밖에서는 할 수 없고, NAT Gateway 요금도 나오지 않음. **AWS 화면에서 녹음을 내려받거나 지울 수 없는 것이 정상** |
| 목록 보기는 서버의 권한만 VPC endpoint로 제한 | 없는 파일과 권한 오류를 구분하려면 필요함. 버킷 전체에서 막으면 AWS 화면과 CloudFormation의 확인까지 막힐 수 있음. 이름은 임의의 값이라 회원을 알 수 없음 |
| 부분 재생은 필요한 부분만 S3에서 읽음 | Safari는 2바이트를 먼저 묻고 다시 요청함. 그때마다 전체를 읽지 않음 |

### 24시간과 실제로 지워지는 시각

| 시각 | 되는 일 |
|---|---|
| 보류·실패한 때부터 24시간 | 다시 분석이 바로 막힘. 보류·실패한 녹음은 처음부터 재생할 수 없음 |
| 그 뒤 15분마다 | 서버의 정기 정리가 파일을 지움. 늦어도 16분쯤 뒤. 실패하면 다음 15분에 다시 함 |
| 올린 지 7일 | 서버의 정리가 오래 멈췄을 때 S3가 `temp/`의 파일만 지움. 하루 단위라 며칠 더 걸릴 수 있음 |

S3의 7일 규칙은 보조 수단이고 Feedback only에만 있습니다. 두 가지를 주의합니다.

- 분석이 끝나지 않은 채 멈춘 연습은 24시간이 시작되지 않습니다. 오래 걸린 분석을 끝내는 `fail_late()`를 아직 아무도 부르지 않기 때문입니다. Feedback only의 파일은 7일 뒤 S3가 지우지만, **Save의 파일은 누가 정리할 때까지 남습니다.**
- 보류·실패한 Save의 녹음도 서버의 정리만 지웁니다. 정리가 45분 동안 성공하지 못하거나 48시간이 지난 파일이 남으면 [모니터링](#모니터링)이 이메일로 알립니다.

### 만들기

서버, DB, CloudFront를 만들고 이 기능이 들어 있는 커밋을 배포한 뒤에 합니다. 예전 커밋은 이 설정을 읽지 못합니다.

1. 네트워크 스택을 최신 `01-network.yaml`로 업데이트합니다. 새 Export 하나(`united-pilates-dev-s3-endpoint`)만 생기고 리소스는 바뀌지 않아야 합니다.
2. 이미 만든 서버 스택이면 최신 `02-server.yaml`로 업데이트합니다. 서버가 새 설정 이름 두 개를 읽을 수 있게 됩니다. 변경 목록에 서버의 `Replacement`가 없어야 합니다.
3. `05-recordings.yaml`로 스택을 만들고 종료 방지를 켭니다.
4. 서버에서 실행합니다.

   ```bash
   sudo systemctl restart united-pilates
   sudo up-manage check_recording_storage
   ```

   마지막 줄이 `All checks passed.`면 됩니다. 확인용 파일을 하나 만들었다 지우고, 회원의 녹음은 건드리지 않습니다.
5. 버킷의 설정을 CloudShell에서 확인합니다. 읽기만 합니다.

   ```bash
   export AWS_DEFAULT_REGION=ap-southeast-2
   BUCKET=$(aws cloudformation list-exports --output text --query "Exports[?Name=='united-pilates-dev-recordings'].Value")
   aws s3api get-public-access-block --bucket $BUCKET
   aws s3api get-bucket-encryption --bucket $BUCKET
   aws s3api get-bucket-versioning --bucket $BUCKET
   aws s3api get-bucket-lifecycle-configuration --bucket $BUCKET
   aws s3api get-bucket-policy --bucket $BUCKET --query Policy --output text
   ```

   | 명령 | 통과 기준 |
   |---|---|
   | public access block | 네 값이 모두 `true` |
   | encryption | `AES256` |
   | versioning | 아무것도 나오지 않음. `Enabled`면 안 됨 |
   | lifecycle | `temp/`, 7일 규칙 하나만 |
   | policy | `HttpsOnly`와 `OnlyThroughTheEndpoint`가 있음 |

### 정리 명령

15분마다 `united-pilates-cleanup.timer`가 자동으로 실행합니다. 사람이 볼 때 씁니다.

| 할 일 | 명령 |
|---|---|
| 정리할 개수만 보기 | `sudo up-manage clear_recordings` |
| 바로 정리하기 | `sudo up-manage clear_recordings --delete` |
| `original/`의 모르는 파일 하나 지우기 | `sudo up-manage clear_recordings --delete-unknown 이름` |
| DB와 버킷을 비교해 한쪽에만 있는 것 보기 | `sudo up-manage clear_recordings --compare` |
| 48시간이 지나도 `temp/`, `saving/`에 남은 파일의 수. 읽기만 함 | `sudo up-manage clear_recordings --count-overdue` |
| 마지막 정리의 결과 | `systemctl status united-pilates-cleanup` |

`original/`의 모르는 파일은 `--delete`로도 지우지 않고 첫 명령에 이름만 나옵니다. 까닭을 확인한 뒤 하나씩 지웁니다. **되살릴 수 없습니다.** DB에 있는 녹음과 하루가 지나지 않은 파일은 거절합니다.

### DB를 복원한 뒤

[백업에서 복원하기](#백업에서-복원하기) 7번까지 끝내고, **서버와 정기 정리가 멈추고 [외부 접근](#외부-접근-막기)이 막힌 채로** 시작합니다. 미리 연결을 끊지 못했어도 버킷과 다른 DB면 저장과 재생은 503, 정리는 실패로 멈춥니다. 다만 주소가 같고 사라진 녹음이 없으면 알아채지 못하므로 끊는 것을 빠뜨리지 않습니다.

올바른 DB에 연결됐는지 복원한 시각과 데이터 수로 먼저 봅니다. 연결만 잘못한 것이면 연결을 고칩니다. 끊어 둔 적이 없으면 다시 연결할 것도 없습니다.

1. **이력 복원과 모두 로그아웃**: 복원한 DB에는 그 시각 뒤의 기록이 없습니다. 2번에서 적어 둔 것을 [이력 되살리기](#이력-되살리기)로 다시 넣습니다. 관리자를 막거나(`revoke_admin`) OTP를 초기화한 일이 있었으면 다시 합니다. 적어 두지 못했고 예전 DB도 읽을 수 없으면 **녹음을 다시 연결하지 않고** 팀이 정합니다.
2. **파일 확인**: 아무것도 바꾸지 않고, 한쪽에만 있는 것을 보여 줍니다.

   ```bash
   sudo up-manage clear_recordings --compare
   ```

   | 결과 | 뜻 | 할 일 |
   |---|---|---|
   | DB에 없는 `original/` 파일 | 복원한 시각 뒤에 보관한 녹음 | 회원에게 보이지 않지만 자동으로 지워지지 않음 |
   | DB에 없는 `saving/`, `temp/` 파일 | 복원한 시각 뒤에 제출한 녹음 | **정리를 다시 켜면 저장한 지 하루가 지난 것부터 지워짐.** 필요하면 여기서 멈추고, 예전 DB에서 기록을 확인한 뒤 정함 |
   | 파일이 없는 녹음 기록 | 복원한 시각 뒤에 지우거나 옮긴 녹음 | 재생은 404. 옮긴 것은 같은 이름이 `original/`에 있음. 개수가 많으면 DB를 잘못 고른 것 |

3. **다시 연결**: 지우는 것은 없습니다. 예전 DB를 쓰는 서버가 따로 있으면 먼저 끕니다.

   ```bash
   sudo up-manage clear_recordings --connect-db
   ```
4. **서버 안에서 검증**: 서버만 켭니다. 외부 접근은 아직 막혀 있고, 정기 정리도 켜지 않습니다.

   ```bash
   sudo systemctl enable --now united-pilates
   sudo up-check
   sudo up-manage check_recording_storage
   ```

   이어서 [열기 전 확인](#열기-전-확인)을 합니다. 하나라도 다르면 열지 않습니다.
5. **외부 열기**: 1번부터 4번까지 모두 끝났을 때만 [다시 열기](#외부-접근-막기)를 합니다. 내 컴퓨터에서 `check_web.py`가 `ALL CHECKS PASSED`인지 봅니다. 테스트 회원으로 로그인해 녹음을 재생하고, 철회하면 재생이 막히는지 봅니다. 다르면 서버를 멈추고 다시 막습니다.
6. **정리 재개**: 지울 개수를 먼저 보고, 2번에서 정한 것과 맞을 때만 켭니다.

   ```bash
   sudo up-manage clear_recordings
   sudo systemctl enable --now united-pilates-cleanup.timer
   sudo systemctl start united-pilates-cleanup
   systemctl status united-pilates-cleanup
   ```

확인을 마치기 전에는 `up-deploy`를 다시 실행하지 않습니다. 외부 접근은 막혀 있어도 정기 정리가 켜집니다.

#### 연결을 끊어도 멈추지 않는 것

`--disconnect-db`는 우리 서버의 저장, 재생, 정리만 멈춥니다. **S3의 7일 규칙은 AWS가 직접 실행하므로 서버를 꺼도, DB와 연결을 끊어도 `temp/`의 파일을 계속 지웁니다.**

| 위치 | 끊은 동안 |
|---|---|
| `temp/` (Feedback only) | 올린 지 7일이 지나면 S3가 지움. 되살릴 수 없음. 복원한 DB에는 기록이 남아 `--compare`의 "파일이 없는 녹음 기록"에 나올 수 있음 |
| `saving/`, `original/` (Save) | S3의 자동 삭제가 없어 그대로 남음 |

복원이 길어지면 `temp/`의 확인을 먼저 합니다. 원래 24시간만 두는 녹음이므로 더 오래 두려고 규칙을 끄지 않습니다. 꼭 꺼야 하면 보관 기준이 바뀌는 일이라 먼저 승인을 받습니다.

#### 이력 보기

예전 DB에 연결된 동안 실행합니다. 첫 줄의 시각은 복원할 시각이고, 호주 시각으로 적습니다. 회원 번호와 시각만 나옵니다. 화면에서 확인하고, 파일로 남겼으면 복원이 끝난 뒤 지웁니다.

```bash
sudo up-manage shell -v0 -c "
since = '2026-01-01 09:00'
from datetime import datetime; from zoneinfo import ZoneInfo
from accounts.models import ConsentRecord, DeletionRequest
at = datetime.fromisoformat(since).replace(tzinfo=ZoneInfo('Australia/Sydney'))
for one in ConsentRecord.objects.filter(withdrawn_at__gte=at): print('withdrawn', one.user_id, one.withdrawn_at)
for one in DeletionRequest.objects.filter(requested_at__gte=at): print('deletion', one.user_id, one.status, one.requested_at)
for one in DeletionRequest.objects.filter(cancelled_at__gte=at): print('cancelled', one.user_id, one.cancelled_at)
"
```

철회한 뒤에 다시 동의한 회원도 `withdrawn`에 나옵니다. 그대로 철회로 되돌리면 재생이 막히고 회원이 다시 동의하면 됩니다. 취소한 탈퇴는 되살리지 않아도 됩니다. 회원이 "탈퇴 중" 화면에서 다시 취소할 수 있습니다.

#### 이력 되살리기

복원한 DB에 연결해 실행합니다. 적어 둔 회원 번호와 요청 시각을 넣습니다. 같은 것을 두 번 넣어도 한 번만 반영됩니다. 마지막 두 줄은 **모든 회원과 관리자를 로그아웃**합니다. 복원하면 이미 로그아웃한 기기의 로그인도 되살아나기 때문입니다.

```bash
sudo up-manage shell -v0 -c "
withdrawn = []
deletions = {}
from datetime import datetime
from django.contrib.sessions.models import Session
from allauth.usersessions.models import UserSession
from django.utils import timezone
from accounts.models import ConsentRecord, DeletionRequest, User
agreed = ConsentRecord.objects.filter(consent_version__kind='recording_ai', withdrawn_at=None)
print('withdrawn', agreed.filter(user_id__in=withdrawn).update(withdrawn_at=timezone.now()))
found = User.objects.in_bulk(deletions)
print('not in this database', set(deletions) - set(found))
for pk in found:
    at = datetime.fromisoformat(deletions[pk])
    if not DeletionRequest.objects.filter(user_id=pk).exclude(status='cancelled').exists():
        DeletionRequest.objects.create(user_id=pk, requested_at=at, scheduled_at=at + DeletionRequest.WAIT)
UserSession.objects.all().delete()
Session.objects.all().delete()
"
```

- `withdrawn`은 `[3, 8]`, `deletions`는 `{5: '2026-01-01 10:20:30+00:00'}`처럼 적습니다. 상태가 `received`인 탈퇴 요청만 넣습니다.
- 복원한 시각 뒤에 새로 가입한 회원은 DB에 없어 `not in this database`에 나옵니다. 되살릴 것이 없습니다.

#### 열기 전 확인

이력을 되살릴 때 쓴 `withdrawn`과 `deletions`의 회원 번호를 넣습니다. 읽기만 합니다.

```bash
sudo up-manage shell -v0 -c "
withdrawn = []
deletions = []
from django.contrib.sessions.models import Session
from allauth.usersessions.models import UserSession
from accounts.consents import is_recording_withdrawn
from accounts.deletion import get_open_request
from accounts.models import User
from practice.models import Attempt
users = User.objects.in_bulk
print('sessions', Session.objects.count() + UserSession.objects.count())
print('not withdrawn', [pk for pk, one in users(withdrawn).items() if not is_recording_withdrawn(one)])
print('no deletion request', [pk for pk, one in users(deletions).items() if not get_open_request(one)])
print('admins', list(User.objects.filter(is_staff=True, is_active=True).values_list('pk', flat=True)))
print('members', User.objects.filter(is_staff=False).count(), 'practices', Attempt.objects.count())
print('last practice', Attempt.objects.order_by('-created_at').values_list('created_at', flat=True).first())
"
```

| 줄 | 통과 기준 |
|---|---|
| `sessions` | `0`. 아니면 누가 들어왔거나 로그아웃이 안 된 것이므로 외부 차단부터 다시 확인 |
| `not withdrawn`, `no deletion request` | 둘 다 `[]`. 복원한 시각 뒤에 녹음 동의까지 새로 한 회원은 여기 나올 수 있음. 동의 기록이 없으므로 녹음도 없음 |
| `admins` | 지금 권한이 있어야 할 관리자의 번호만 |
| `members`, `practices` | 예상한 수. 복원 전보다 조금 적을 수 있음 |
| `last practice` | 복원할 시각보다 앞. UTC로 나옴 |

### 문제가 생겼을 때

| 증상 | 까닭 | 할 일 |
|---|---|---|
| 서버가 켜지지 않고 로그에 `RECORDING_BUCKET is required` | 설정이 하나만 있음 | 녹음 스택이 `CREATE_COMPLETE`인지 확인 |
| 녹음 제출과 재생이 503, 로그에 `StorageDenied` | 서버 권한, 버킷 정책, VPC endpoint가 맞지 않음 | `check_recording_storage`를 실행. 네트워크와 녹음 스택이 최신인지 확인 |
| 503, 로그에 `the bucket belongs to another database` | DB를 복원했거나 다른 DB에 연결함 | 위의 [DB를 복원한 뒤](#db를-복원한-뒤) |
| 503, 로그에 `StorageUnavailable` | S3에 연결되지 않거나 버킷이 없음 | 버킷이 있는지, S3 장애인지 확인 |
| 재생이 404 | 만료, 삭제, 녹음 동의 철회, 다른 회원 | 정상일 수 있음. 동의 상태부터 확인 |
| `united-pilates-cleanup`이 `failed` | `sudo journalctl -u united-pilates-cleanup -n 30`에 까닭이 있음 | DB가 다르다고 나오면 위의 [DB를 복원한 뒤](#db를-복원한-뒤). 나머지는 고치면 다음 번에 이어서 함 |

### 녹음 비용

저장은 1GB에 한 달 0.025달러, 저장·목록 요청은 1,000번에 0.0055달러입니다. 15분마다 목록을 보는 비용이 한 달에 약 0.02달러입니다. VPC endpoint는 무료입니다. 60초 녹음 하나는 약 1.9MB입니다. 저장·재생 때 파일의 크기와 버킷의 DB를 확인하는 요청이 더해지지만 1만 번에 0.0044달러라 차이가 거의 없습니다. 재생은 CloudFront의 무료 전송량(한 달 1TB) 안에 듭니다.

### 실제 AWS에서 확인할 녹음 항목

로컬 폴더와 가짜 S3에서만 확인했습니다. 가짜 S3는 권한, 암호화, 네트워크를 검사하지 않으므로 **아래는 모두 미검증입니다.**

- [ ] `check_recording_storage`가 `All checks passed.`이고, 위의 버킷 설정 다섯 가지가 기준에 맞음
- [ ] 테스트 회원으로 제출, 가짜 평가, 재생이 되고 소리의 앞뒤로 옮길 수 있음. Safari에서도 됨
- [ ] 재생 주소를 받은 뒤 녹음 동의를 철회하면 같은 주소가 404. 다시 동의하면 재생됨
- [ ] 로그아웃하면 같은 주소가 401, 탈퇴를 요청하면 403. 다른 회원이 열면 404
- [ ] AWS 화면에서 녹음을 내려받거나 지우려 하면 거절되고, 목록은 보임. 그 상태에서 스택을 업데이트할 수 있음
- [ ] 두 탭 중 하나에서 철회하거나 로그아웃하면 다른 탭의 소리가 멈춤. Safari와 휴대폰에서도 됨
- [ ] `systemctl list-timers united-pilates-cleanup.timer`에 15분 간격으로 나오고, 만료된 녹음이 지워짐
- [ ] `--disconnect-db` 뒤에도 7일이 지난 `temp/` 파일은 S3가 지우고, `saving/`과 `original/`은 그대로임
- [ ] DB를 복원한 뒤 저장과 재생이 503, 정리가 실패로 멈추고 파일 수가 그대로이며, `--connect-db` 뒤에 다시 됨
- [ ] RDS의 앱 계정으로 `clear_recordings`가 됨. DB의 고유 번호를 읽는 권한이 필요함
- [ ] NAT Gateway의 전송량이 녹음 때문에 늘지 않음

## Google 로그인

**개발과 운영은 Google Cloud 프로젝트부터 따로 만듭니다.** Google이 단계마다 프로젝트를 나누라고 정했습니다([Google 정책](https://developers.google.com/identity/protocols/oauth2/policies)). ID, 비밀 값, 돌아올 주소가 섞이지 않습니다.

| 환경 | 돌아올 주소 | ID와 비밀 값 |
|---|---|---|
| 로컬 | `http://localhost:5173/api/v1/auth/google/callback` | `backend/.env` |
| AWS 개발 서버 | 웹 스택의 **Outputs**에 나오는 `GoogleCallbackUrl` | Parameter Store |
| 운영 | 실제 회원 도메인. 아직 없음 | 새 프로젝트에서 새로 만든 값. 저장 위치는 결정 필요 |

### 연결하기

1. 개발용 Google Cloud 프로젝트의 **OAuth 동의 화면**을 만듭니다. 범위는 `openid`, `email`, `profile`만 씁니다.
2. **웹 애플리케이션** 유형의 OAuth 클라이언트를 만들고, **승인된 리디렉션 URI**에 `GoogleCallbackUrl`을 그대로 넣습니다. 관리자 주소는 넣지 않습니다.
3. Parameter Store에 세 값을 **SecureString**, 기본 KMS 키로 넣습니다. `GOOGLE_CALLBACK_URL`은 스택이 만드므로 직접 만들지 않습니다.

   | 이름 | 값 |
   |---|---|
   | `/united-pilates/dev/app/GOOGLE_CLIENT_ID` | 클라이언트 ID |
   | `/united-pilates/dev/app/GOOGLE_CLIENT_SECRET` | 클라이언트 비밀 값 |
   | `/united-pilates/dev/app/GOOGLE_ALLOWED_ACCOUNTS` | 로그인할 수 있는 시험용 Google 계정의 이메일. 쉼표로 이어 적음 |

4. 서버에서 실행합니다. `accounts.W003`과 `accounts.W006`이 나오지 않아야 합니다.

   ```bash
   sudo systemctl restart united-pilates
   sudo up-manage check --deploy
   ```

5. 회원 사이트의 로그인 화면에서 **Continue with Google**을 누릅니다. 약관 문구를 먼저 넣어야 가입을 마칠 수 있습니다.

> **"테스트" 상태는 접속 제한이 아닙니다.** 이름, 이메일, 프로필만 요청하는 앱은 테스트 사용자로 등록하지 않은 사람도 로그인할 수 있습니다([Google 도움말](https://support.google.com/cloud/answer/15549945)). 그래서 개발 서버가 아래 목록으로 직접 막습니다.

### 허용한 계정만 로그인

개발 서버에서는 `GOOGLE_ALLOWED_ACCOUNTS`에 적은 계정만 가입하고 로그인합니다. 로컬과 운영에는 적용하지 않습니다.

| 상황 | 결과 |
|---|---|
| 목록에 없는 계정 | 로그인 화면의 실패 안내로 돌아감. 회원 정보도 가입 대기도 저장하지 않음 |
| 이미 가입한 회원 | 로그인할 때마다 목록을 다시 확인 |
| 목록에서 뺀 회원 | 서버를 다시 켠 뒤 그 기기의 다음 요청에서 로그아웃. 회원 정보와 연습 기록은 그대로 |
| 목록이 비었거나, 주소가 하나라도 틀렸거나, `*`가 있음 | **아무도** 로그인할 수 없음. Google 회원은 모두 로그아웃 |
| `APP_ENV`가 없거나 틀림 | 위와 같음 |

- 바꾸는 방법: Parameter Store에서 값을 고치고 `sudo systemctl restart united-pilates`를 실행합니다. **다시 켜기 전에는 예전 목록을 씁니다.**
- Google 계정 화면에 나오는 주소를 그대로 적습니다. 대소문자는 구분하지 않습니다. Gmail이나 Google Workspace 주소만 됩니다.
- 팀원의 주소도 개인정보입니다. GitHub, 채팅, 문서에 적지 않습니다. 로그에는 거절했다는 사실만 남고 주소는 남지 않습니다.
- UP 회원과 관리자의 로그인에는 영향이 없습니다.

### Google 로그인이 안 될 때

| 증상 | 까닭 | 할 일 |
|---|---|---|
| Google 화면에 `redirect_uri_mismatch` | 등록한 주소가 다름 | `GoogleCallbackUrl`을 다시 복사. `/` 하나도 같아야 함 |
| 바로 로그인 화면으로 돌아오고 로그에 `GOOGLE_* settings are missing` | 값이 없거나 서버를 다시 켜지 않음 | 3번과 4번 확인 |
| 바로 로그인 화면으로 돌아오고 로그에 `APP_ENV or GOOGLE_ALLOWED_ACCOUNTS is missing or wrong` | 허용 목록이 비었거나 틀림 | 쉼표, 공백, `*`, 빠진 `@`를 확인하고 서버를 다시 켬 |
| 로그에 `the account is not in GOOGLE_ALLOWED_ACCOUNTS` | 허용하지 않은 계정이거나, Google이 주인을 보증하지 않는 주소 | 시험용 계정이면 목록에 추가. 아니면 정상 |
| Google에서 돌아온 뒤 로그인 화면의 오류 | 비밀 값이 틀림, 30분이 지남, 회원이 취소함, 같은 결과를 두 번 보냄 | 다시 시도. 계속되면 `sudo journalctl -u united-pilates -n 50`에서 오류 종류 확인. NAT Gateway가 꺼져 있어도 생김 |
| Google 계정으로 가입할 수 없다는 안내 | Gmail이나 Google Workspace가 아닌 이메일 | 정상. 정책대로 막음. 개발 서버에서는 이 안내 대신 위의 실패 안내가 나옴 |
| 관리자 주소에서 404 | 관리자 사이트에서는 회원 로그인이 막혀 있음 | 정상 |

## 이메일

Google 회원의 탈퇴 코드를 **AWS SES 시드니 리전**으로 보냅니다. 서버의 IAM 역할로 보내므로 SMTP 비밀번호가 없습니다. 코드의 유효 시간과 횟수 제한은 [security.md](../../docs/policies/security.md) 7장에 있습니다.

**개발 서버는 팀의 시험용 주소로만 보냅니다.** 아래 세 가지가 따로 막습니다.

| 막는 곳 | 방법 |
|---|---|
| Django | `EMAIL_ALLOWED_RECIPIENTS`에 있는 주소만. 비어 있으면 아무에게도 보내지 않음. 개발에서는 `*`(전체)를 적어도 보내지 않음. `APP_ENV`가 없거나 틀리면 목록이 있어도 보내지 않음 |
| 서버의 IAM 권한 | 정한 발신 주소에서, 같은 목록의 주소로만. 보내기 말고는 아무것도 못 함 |
| SES Sandbox | 인증한 주소로만. 하루 200통, 1초에 1통([AWS 문서](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html)) |

### 이메일 만들기

서버와 CloudFront를 만든 뒤에 합니다. 이미 만든 서버 스택이면 최신 `02-server.yaml`로 먼저 업데이트하고 이 기능이 들어 있는 커밋을 배포합니다.

1. 시험용 이메일 주소를 정합니다. 보내는 주소는 **받은 메일을 열 수 있는 주소**여야 합니다. 실제 회원의 주소는 쓰지 않습니다.
2. `06-email.yaml`로 스택을 만들고 종료 방지를 켭니다. `FromAddress`에 보내는 주소, `TestRecipients`에 받는 주소를 쉼표로 이어 공백 없이 넣습니다. **주소는 AWS 화면에서만 넣고 이 저장소에 적지 않습니다.** Parameter Store에는 암호화하지 않은 일반 값으로 저장되고, AWS 계정에 들어올 수 있는 사람만 봅니다.
3. 보내는 주소로 온 AWS 메일의 링크를 24시간 안에 누릅니다.
4. 받는 주소도 하나씩 인증합니다. SES 화면(리전은 **Sydney**)의 **Identities**, **Create identity**, **Email address**에서 넣고, 온 메일의 링크를 누릅니다. 보내는 주소와 같으면 다시 하지 않습니다.
5. 서버에서 실행합니다. `accounts.W004`가 나오지 않고, 오류 없이 끝나고, 메일이 도착하면 됩니다.

   ```bash
   sudo systemctl restart united-pilates
   sudo up-manage check --deploy
   sudo up-manage sendtestemail 받는_주소
   ```

6. Google로 가입한 시험용 회원으로 탈퇴 화면에서 코드를 받아 봅니다. 그 회원의 주소가 `GOOGLE_ALLOWED_ACCOUNTS`와 `TestRecipients`에 모두 있어야 합니다.

받는 사람을 바꿀 때는 스택의 `TestRecipients`를 바꾸고, 새 주소를 4번처럼 인증하고, 서버를 다시 켭니다. `EMAIL_SENDER`, `EMAIL_FROM`, `EMAIL_ALLOWED_RECIPIENTS`는 스택이 만들므로 직접 만들지 않습니다.

### 이메일이 안 갈 때

회원에게는 잠시 뒤 다시 하라는 503만 보냅니다. 까닭은 로그에 종류로만 남고, 주소와 코드는 남지 않습니다. `sudo journalctl -u united-pilates -n 50`으로 봅니다.

| 로그나 명령의 오류 | 까닭 | 할 일 |
|---|---|---|
| `EnvironmentUnclear` | `APP_ENV`가 없거나 틀렸거나, 운영이라면서 `TEST_DATA_HOST`나 `TEST_DATA_DB`가 있음 | [개발과 운영의 구분](#개발과-운영의-구분) 확인 |
| `RecipientNotAllowed` | 목록에 없는 주소. 화면에서 요청했으면 로그에 `Deletion code refused` | 시험용 주소가 맞으면 `TestRecipients`에 추가. 아니면 정상 |
| `EmailDenied` | 서버 권한이 없거나 발신 주소가 스택과 다름 | 이메일 스택이 `CREATE_COMPLETE`인지, 서버를 다시 켰는지 확인 |
| `EmailRefused` | 주소를 인증하지 않음, Sandbox, 계정의 발송이 멈춤 | SES 화면에서 주소가 `Verified`인지, 계정에 경고가 있는지 확인 |
| `EmailUnavailable` | SES 장애, 한도 초과, 연결 실패 | NAT Gateway와 AWS 상태 확인. 잠시 뒤 다시 |
| 오류는 없는데 오지 않음 | 스팸함, 반송 | 스팸함 확인. 아래 설명 참고 |

- **서버는 한 번만 보냅니다.** 답이 늦을 때 자동으로 다시 보내면 같은 메일이 두 번 갈 수 있기 때문입니다. 보내지 못한 코드는 바로 무효가 되고, 회원이 60초 뒤에 다시 요청합니다.
- SES가 메일을 받아 준 것과 도착한 것은 다릅니다. 반송과 스팸 신고는 아직 서버가 알지 못합니다. SES 화면의 **Reputation metrics**에서 봅니다.
- Gmail 주소를 발신 주소로 쓰면 스팸함으로 가거나 거절될 수 있습니다. 개발에서만 쓰고, 운영은 도메인으로 보냅니다.

### 운영에서 보내기 전에

1. 회원 사이트의 도메인을 SES에 인증하고 DKIM과 DMARC를 넣습니다. 주소 하나만 인증해서 쓰지 않습니다.
2. SES 화면의 **Account dashboard**에서 **Request production access**를 신청합니다. 리전마다 따로 받고, 첫 답은 96시간 안에 옵니다. 반송과 스팸 신고를 어떻게 처리할지 함께 적습니다.
3. 반송과 스팸 신고를 받는 방법을 만듭니다. 비율이 높으면 AWS가 발송을 멈춥니다.
4. 운영용 스택을 따로 만듭니다. `06-email.yaml`은 `dev`만 받습니다. 운영에서는 `APP_ENV=production`과 `EMAIL_ALLOWED_RECIPIENTS=*`를 적습니다. 비워 두면 아무에게도 보내지 않고 `check --deploy`가 실패합니다.

이메일은 1,000통에 0.10달러이고 기본요금은 없습니다([SES 요금](https://aws.amazon.com/ses/pricing/)). 스택을 만들어 두는 것은 무료입니다.

### 실제 AWS와 Google에서 확인할 항목

자동 테스트와 흉내 낸 Google·SES에서만 확인했습니다. 흉내 낸 SES는 IAM 권한과 Sandbox를 검사하지 않습니다. **아래는 모두 미검증입니다.**

- [ ] 실제 Google 계정으로 가입, 로그아웃, 재로그인, 취소가 되고 회원 화면으로 돌아옴
- [ ] 이미 가입한 회원이 다시 로그인하면 기록이 그대로임
- [ ] 허용 목록에 없는 실제 Google 계정은 가입되지 않고, 개발 DB에 이름과 이메일이 남지 않음
- [ ] 목록에서 빼고 서버를 다시 켜면 로그인해 둔 기기가 로그아웃됨
- [ ] 목록을 지우고 다시 켜면 Google 로그인이 모두 막히고 UP 로그인은 됨
- [ ] Google 화면에 앱 이름이 맞게 나오고, 요청하는 정보가 이름, 이메일, 프로필뿐임
- [ ] 회원 주소와 관리자 주소의 `/api/v1/auth/google/callback`이 각각 로그인 화면으로 이동, 404
- [ ] 시험용 주소로 `sendtestemail`이 도착함
- [ ] Google 회원이 탈퇴 코드를 받아 본인 확인을 마침. 영어, 한국어, 중국어 메일이 깨지지 않음
- [ ] 목록에 없는 주소로 `sendtestemail`을 하면 `RecipientNotAllowed`
- [ ] 목록에는 있지만 인증하지 않은 주소로 보내면 `EmailRefused`
- [ ] 서버의 권한이 정말 막는지: 서버에서 다른 발신 주소나 다른 받는 주소로 SES를 직접 부르면 `AccessDenied`
- [ ] 이메일 스택을 지운 뒤에는 코드 요청이 503이고 다른 기능은 그대로임
- [ ] 서버 로그와 CloudFront에 코드, 이메일 주소, Google의 `code`가 남지 않음

## 모니터링

서버, DB, 녹음 정리, 배포에 문제가 생기면 이메일로 알립니다. 알림을 받은 뒤 할 일은 [operations.md](../../docs/handover/operations.md#알림이-왔을-때)에 있습니다. **개발용 기준**이고, 실제 AWS에서는 아직 확인하지 않았습니다.

```text
서버의 monitor.py (5분마다) ─ 지표 10개 → CloudWatch 알람 10개 ┐
                            └ 로그     → CloudWatch Logs (14일)  ├→ SNS → 이메일
AWS가 재는 EC2, RDS 지표 ──────────→ CloudWatch 알람 4개 ┤
RDS 이벤트(중지, 자동 시작, 장애) ───────────────────┘
```

### 이렇게 만든 이유

| 선택 | 이유 |
|---|---|
| CloudWatch Agent 대신 [monitor.py](server/monitor.py) | 정리, 배포, DB 상태는 어차피 직접 확인해야 함. 새 패키지와 늘 켜진 프로그램이 없음. 대신 로그가 최대 5분 늦음 |
| 서버 알람만 "지표가 없음"도 장애로 봄 | 서버, NAT Gateway, monitor.py 중 무엇이 멈춰도 알 수 있음. 나머지까지 그렇게 하면 같은 장애로 메일이 한꺼번에 옴. 나머지는 값이 없으면 상태를 그대로 두므로, 확인하지 못한 것을 복구된 것으로 알리지도 않음 |
| 모니터링 전용 알람 하나 | 서버는 정상인데 확인이나 로그 전송만 실패하는 것을 알림. 실패한 부분만 빼고 나머지는 계속 보냄 |
| `/opt/united-pilates/monitor.py`로 복사해서 실행 | 모니터링이 없는 예전 버전으로 되돌려도 알림이 계속됨 |
| 배포가 끝난 뒤에 켜고, 실패해도 배포는 성공 | 모니터링의 문제가 서비스, 배포, 되돌리기를 막지 않음 |
| 503은 까닭을 확인한 것만 빼고 셈 | 아래 [정상인 503](#정상인-503) 참고 |
| CPU 사용률 대신 CPU 크레딧 | `t4g.small`은 크레딧을 다 쓰면 느려짐. 그 전에 알림 |
| CloudFront의 오류율은 쓰지 않음 | 정상인 503까지 셈. 대신 공개 주소로 직접 접속해 봄 |

### 정상인 503

개발 서버에는 Neo4j와 AI가 없어 503이 정상인 API가 있습니다. **주소만 보고 빼지 않고, 아직 준비하지 않은 것을 확인했을 때만 뺍니다.** 준비한 뒤에는 고칠 것 없이 장애로 셉니다. 500, 502, 504는 언제나 셉니다.

| API | 정상 | 장애로 셈 |
|---|---|---|
| 콘텐츠 | `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`가 모두 없음 | 하나라도 있는데 503 (연결 장애, 빠진 값) |
| 챗봇 | `MEMBER_CHAT_RETRIEVAL`이 `true`가 아님 | 켠 뒤의 503 (모델이나 Neo4j의 장애) |
| 약관 | 이 서버에서 약관을 한 번도 등록하지 않음 | 등록한 약관이 사라짐. `database-down`도 옴 |

콘텐츠와 챗봇은 `gunicorn.conf.py`가 설정을 보고 접근 로그 끝에 `(not set up)`을 붙입니다. 이 표시가 없는 예전 버전으로 되돌리면 정상인 503도 알림이 옵니다.

### 만들기

서버와 DB 스택을 만들고 이 기능이 있는 커밋을 배포한 뒤에 합니다.

1. `07-monitoring.yaml`로 스택(`united-pilates-dev-monitoring`)을 만듭니다. `AlertEmail`에 알림을 받을 주소를 넣고 종료 방지를 켭니다.
2. AWS가 보낸 확인 메일의 링크를 누릅니다. **누르기 전에는 알림이 오지 않습니다.**
3. 서버에서 한 번 실행해 봅니다. `failed`가 없어야 합니다. `OverdueRecordings`는 두 번째부터 나옵니다.

   ```bash
   sudo systemctl start united-pilates-monitor
   sudo journalctl -u united-pilates-monitor -n 20
   ```

4. 10분 뒤 CloudWatch의 알람 14개가 `OK`인지 봅니다. 값이 아직 없는 알람은 `INSUFFICIENT_DATA`일 수 있습니다.

- 스택을 만들기 전에는 monitor.py가 `AccessDenied`를 적고 끝납니다. 서버에는 영향이 없습니다.
- 이 기능이 없던 서버에는 `sudo up-deploy dev`를 **두 번** 실행해야 켜집니다. 첫 배포는 예전 `up-deploy`가 하기 때문입니다. 새로 만든 서버는 바로 켜집니다.
- `00-budget.yaml`을 예전에 만들었으면 새 파일로 업데이트합니다. 하루 예산이 추가됩니다.
- CloudFront 스택과 화면 배포 사이에는 화면이 없어 `site-down`이 옵니다. 화면을 배포하면 풀립니다.

### 보내는 로그

Django, 정기 정리, 배포 복구, 모니터링의 로그만 `/united-pilates/dev/server`로 보냅니다. sudo 기록 같은 다른 시스템 로그, CloudFront 접근 로그, PostgreSQL 로그는 보내지 않습니다.

- **보내는 것만 정합니다**: [monitor.py](server/monitor.py)의 `LINES`에 적은 모양과 정확히 같은 줄만 보내고, 나머지는 내용 전체를 `<hidden>`으로 바꿉니다. 비밀번호, 토큰, 쿠키가 처음 보는 모양으로 찍혀도 나가지 않습니다. 남는 것은 시각, 결과 코드, 오류의 종류, 코드 위치입니다.
- **주소**: `PATH_WORDS`에 적은 낱말만 남고 나머지는 `<id>`가 됩니다. 새 API의 주소가 `<id>`로 보이면 낱말을 더합니다.
- **Django의 문구**: 배포된 버전의 `config/logs.py`의 `ALLOWED_TEXTS`를 그대로 씁니다. 두 곳에 적지 않습니다.
- **숨긴 줄 보기**: 서버에서 `sudo journalctl -u united-pilates`로 봅니다. 14일 동안 있습니다.
- **보내지 못했을 때**: 받았다는 답이 온 위치만 저장하므로 다음 번에 그 뒤부터 보냅니다. 재부팅해도 같습니다. 명령은 성공했지만 일부가 거절된 답이면 거절된 줄부터 다시 보냅니다. 한 번에 최대 0.9MB이고 남은 것은 다음 번에 보냅니다. 너무 오래되어 AWS가 받지 않는 로그(14일)는 다시 보낼 수 없어 넘어가고, 줄 수를 적고 실패로 셉니다.
- **두 번 갔을 때**: AWS가 받았는데 답이 오지 않으면 같은 로그를 다시 보냅니다. CloudWatch에는 두 줄로 보이지만 줄마다 붙인 번호가 같습니다. Logs Insights에서 `dedup @message`로 합쳐 봅니다. 5xx의 수는 서버에서 따로 세므로 늘지 않습니다.
- **서버의 권한**: `united-pilates/dev`의 지표와 위 로그 하나에 보내기만 됩니다. 읽거나 지울 수 없습니다.

```text
fields @timestamp, @message
| filter @message like /ERROR|CRITICAL| 5\d\d /
| dedup @message
| sort @timestamp desc
```

### 비용

시드니 요금(2026년 12월, 세금 제외)입니다. 무료 범위는 계정 전체에서 달마다 주어지고, 이 계정에서 CloudWatch를 다른 곳에 쓰지 않는다고 보았습니다.

| 항목 | 쓰는 양 | 무료 범위가 있을 때 | 무료 범위를 모두 썼을 때 |
|---|---|---|---|
| 직접 보내는 지표 | 10개 | 0달러 (10개까지) | 3.00달러 |
| 알람 | 14개 | **0.40달러** (10개까지) | 1.40달러 |
| 로그 | 한 달 약 0.1GB | 0달러 (5GB까지) | 약 0.07달러 |
| 요청 | 한 달 약 9,000번 | 0달러 (100만 번까지) | 약 0.09달러 |
| SNS 이메일, 예산 알림, RDS 이벤트 | | 0달러 | 0달러 |
| **합계** | | **한 달 약 0.40달러** | **한 달 약 4.6달러** |

무료 지표 10개를 모두 썼습니다. 지표를 더하면 하나에 월 0.30달러, 알람은 0.10달러가 늘어납니다. [CloudWatch 요금](https://aws.amazon.com/cloudwatch/pricing/)

### 비용이 새는 곳 찾기

- **예산 알림**: `00-budget.yaml`이 한 달 금액과 하루 금액(4달러)을 봅니다. 하루 예산은 세금을 뺀 금액이고, 청구 자료가 늦어 보통 다음 날 옵니다.
- **안 쓰는 리소스**: AWS CloudShell에서 실행합니다. 읽기만 하고 요금이 없습니다. 멈춘 서버, 두 개 이상이거나 서버 없이 켜진 NAT Gateway, 안 쓰는 공인 IP와 디스크, 스택 밖의 DB, 직접 만든 스냅샷, 보관 기간이 없는 로그를 보여 줍니다.

  ```bash
  python3 infra/aws/check_resources.py
  ```

### 실제 AWS에서 확인할 모니터링 항목

- [ ] 확인 메일의 링크를 누른 뒤 알람 14개가 `OK`
- [ ] `sudo systemctl stop united-pilates`를 하면 15분 안에 `server-down`과 `deploy-failed` 메일이 오고, 다시 켜면 풀렸다는 메일이 옴
- [ ] `sudo systemctl stop united-pilates-monitor.timer`를 해도 15분 안에 `server-down`이 옴. 확인한 뒤 다시 켬
- [ ] `sudo systemctl stop united-pilates-cleanup.timer`를 하면 약 45분 뒤 `cleanup-late`가 옴. 확인한 뒤 다시 켬
- [ ] 콘텐츠의 503에는 `server-errors`가 오지 않음
- [ ] `07-monitoring.yaml`의 로그 권한을 잠시 빼면 약 20분 뒤 `monitoring-failed`만 오고, 되돌리면 풀리며 그동안의 로그가 모두 들어옴
- [ ] Logs Insights에서 이메일(`/@\w+\.\w+/`), IP, 회원 번호가 나오지 않음
- [ ] `<hidden>`이 된 줄을 서버의 로그와 비교해, 장애를 찾는 데 꼭 필요한 모양이 빠지지 않음
- [ ] 서버의 권한이 정말 막는지: 서버에서 `aws logs describe-log-groups --region ap-southeast-2`와 다른 이름의 `put-metric-data`가 `AccessDenied`
- [ ] monitor.py가 한 번에 60초를 넘지 않고, CPU 크레딧이 줄어들지 않음
- [ ] RDS를 멈추면 메일이 옴. 멈추기 전에 알리고 다시 켬
- [ ] `check_resources.py`가 `NOT CHECKED` 없이 끝남
- [ ] 한 달 뒤 Billing의 CloudWatch 금액이 위 표와 비슷함

## 네트워크

| Subnet | 주소 | 두는 것 | 인터넷으로 나가는 길 |
|---|---|---|---|
| public a, b | `10.20.0.0/24`, `10.20.1.0/24` | NAT Gateway만 | 인터넷 게이트웨이 |
| app a, b | `10.20.10.0/24`, `10.20.11.0/24` | Django 서버 | NAT Gateway. 꺼져 있으면 없음 |
| db a, b | `10.20.20.0/24`, `10.20.21.0/24` | PostgreSQL | 없음 |

| 보안 그룹 | 들어오는 것 | 나가는 것 |
|---|---|---|
| app | CloudFront VPC origin에서 오는 8000만. `04-web.yaml`에서 열기 전에는 없음 | HTTPS(443), DB(5432). Google과 SES도 HTTPS |
| db | app에서 오는 5432만 | 없음 |

SSH(22)는 열지 않습니다. 서버에는 Session Manager로 접속합니다.

## 개발과 운영의 구분

서버는 자신이 개발인지 운영인지 짐작하지 않고 `APP_ENV`만 봅니다. 개발 서버의 값 `dev`는 [settings.env](server/settings.env)에 있고 Parameter Store로는 바꿀 수 없습니다.

| `APP_ENV` | 실제 이메일 | Google 로그인 |
|---|---|---|
| `dev` | 시험용 주소로만. `*`는 무시 | 허용한 계정만 |
| `production` | 모든 회원(`*`를 적었을 때) | 모든 회원 |
| `production`인데 테스트 데이터 설정이나 `DJANGO_DEBUG=True`가 있음 | 막힘 | 막힘 |
| 없음, 다른 값, 대소문자나 공백이 다름 | 막힘 | 막힘. 로컬(`DJANGO_DEBUG=True`)에서 비워 둔 것만 예외 |

잘못된 설정은 `check --deploy`가 `accounts.E002`, `W004`, `W006`으로 알립니다.

## 개발 환경에만 적용하는 기준

| 항목 | 개발 환경 | 운영 환경 |
|---|---|---|
| CloudFront와 서버 사이 | AWS 내부망 HTTP. 합성 데이터만 사용 | HTTPS를 적용한 뒤에 배포 |
| 서버·접근·DB 로그 보관 | 14일 | 따로 정함 |
| 녹음 제출과 자동 정리 | 테스트 회원만 제출. 15분마다 정리 | 둘 다 막혀 있음. 운영용 버킷도 없음. 보관 기간이 승인된 뒤에 정함 |
| Google 로그인 | 개발용 Google Cloud 프로젝트. 허용한 계정만 | 운영용 프로젝트를 따로 만듦 |
| 이메일 | 시험용 주소로만 | 모든 회원. 도메인 인증과 AWS 승인 뒤 |
| 알림 기준 | 정리 45분, 미정리 파일 48시간, 하루 4달러 등 `07-monitoring.yaml`과 `00-budget.yaml`의 값 | 따로 정함. 두 파일 모두 `dev`만 받음 |
| 관리자 활동 기록(`accounts_adminlog`) | 기존 정책 그대로. 자동으로 지우지 않음 | 기존 정책 그대로 |

실제 회원 정보는 개발 환경에 넣지 않습니다. 운영 기준은 [security.md](../../docs/policies/security.md) 8장을 따릅니다.

## 지우기

만든 순서의 반대로 지웁니다. CloudFront 스택은 화면용 S3의 파일을 먼저 모두 지워야 하고, 15분 넘게 걸릴 수 있습니다. 다른 스택이 네트워크를 쓰고 있으면 AWS가 삭제를 거절합니다. DB는 스택을 지워도 남으므로, 남은 DB를 RDS 화면에서 따로 지워야 네트워크를 지울 수 있습니다. 녹음 버킷도 스택을 지운 뒤에 남습니다. 버킷 정책이 삭제를 막고 있으므로, S3 화면에서 정책의 `OnlyThroughTheEndpoint` 문장을 먼저 지운 뒤 파일을 비우고 버킷을 지웁니다. 지운 녹음은 되살릴 수 없습니다. 모니터링 스택을 지우면 CloudWatch의 로그도 함께 지워지고, 서버의 monitor.py는 보내지 못할 뿐 서비스에는 영향이 없습니다. 이메일 스택은 지워도 남는 비용이 없고, 직접 인증한 받는 주소는 SES 화면에서 지웁니다. Google Cloud의 클라이언트는 따로 지웁니다. 비용 알림은 다른 리소스가 모두 없어진 것을 확인한 뒤 마지막에 지웁니다.
