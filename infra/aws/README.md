# AWS 개발 환경

공용 개발 서버를 CloudFormation으로 만드는 파일입니다. 리전은 시드니(`ap-southeast-2`)이고, 이 프로젝트만 쓰는 AWS 계정에 만듭니다.

이 저장소는 공개되어 있습니다. **계정 번호, 이메일, 서버 주소, 비밀 값을 이 폴더에 적지 않습니다.** 필요한 값은 AWS 화면에서만 넣습니다.

## 만드는 순서

| 순서 | 파일 | 스택 이름 | 만드는 것 | 비용 |
|---|---|---|---|---|
| 0 | `00-budget.yaml` | `united-pilates-dev-budget` | 계정 전체의 월 비용 이메일 알림 | 무료 |
| 1 | `01-network.yaml` | `united-pilates-dev-network` | VPC, Subnet, 라우팅, 보안 그룹 | NAT Gateway를 켜기 전까지 무료 |
| 2 | `02-server.yaml` | `united-pilates-dev-server` | Django 서버와 서버의 권한 | 유료. NAT Gateway도 켜야 함 |
| 3 | `03-database.yaml` | `united-pilates-dev-database` | 개발용 PostgreSQL과 접속 주소 설정 | 유료. 한 달에 약 21달러 |

화면과 녹음 저장소는 다음 단계에서 추가합니다. Neo4j는 담당자와 협의할 때까지 만들지 않습니다. 그동안 관리자 콘텐츠 등록 API는 이 서버에서 503으로 답합니다.

### AWS 화면에서 만들기

1. AWS에 관리자 권한이 있는 IAM 사용자로 로그인하고 오른쪽 위에서 **Sydney**를 고릅니다. 루트 사용자는 쓰지 않습니다.
2. CloudFormation에서 **Create stack**, **With new resources**를 누르고 파일을 올립니다.
3. 스택 이름과 값을 넣습니다.
   - `00-budget.yaml`: `AlertEmail`에 알림을 받을 이메일
   - `01-network.yaml`: `CreateNatGateway`는 `false` 그대로
   - `02-server.yaml`: 아래 [서버](#서버)에서 준비한 `ImageId`와 `CommitSha`
   - `03-database.yaml`: 바꿀 값 없음. 아래 [DB](#db)에서 비밀번호를 먼저 준비
4. 스택 옵션에서 **Termination protection**(종료 방지)을 켭니다.
5. 만든 뒤 상태가 `CREATE_COMPLETE`인지 확인합니다.

비용 알림은 이 AWS 계정의 **전체 비용**(모든 리전과 서비스, 세금 포함, 크레딧을 빼기 전)을 기준으로 합니다. 리소스를 멈추지는 않습니다.

Subnet의 가용 영역은 시드니의 `a`와 `b`로 고정했습니다. 만든 뒤에 가용 영역이나 주소 범위를 바꾸면 Subnet이 새로 만들어지므로 바꾸지 않습니다.

바꿀 때는 바로 업데이트하지 않고 **Change set**(변경 목록)을 먼저 만듭니다. `Replacement`가 `True`이거나 `Remove`가 있으면 까닭을 확인할 때까지 실행하지 않습니다. NAT Gateway를 끌 때의 `Remove` 3개는 정상입니다.

## NAT Gateway 켜고 끄기

NAT Gateway는 켜져 있는 시간만큼 비용이 나옵니다. 공인 IP를 포함해 한 달에 약 47달러이고, 처리한 데이터 1GB마다 0.059달러가 더 나옵니다.

- **켜기**: 서버를 만들 때(STEP 3) `CreateNatGateway`를 `true`로 바꿔 네트워크 스택을 업데이트합니다. NAT Gateway, 공인 IP, 라우팅 1개가 추가됩니다.
- **끄기**: `false`로 되돌리면 세 개가 지워지고 비용이 멈춥니다. 다시 켜면 공인 IP가 바뀝니다.
- 꺼져 있는 동안에는 서버 접속(Session Manager), Google 로그인, 이메일, 로그 전송, 패키지 설치가 되지 않습니다.

## 서버

서버에는 데이터를 저장하지 않습니다. 문제가 생기면 스택을 지우고 다시 만들 수 있습니다.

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

**AWS는 STEP 4 PR을 dev에 병합한 커밋부터 구축합니다.** STEP 3만 들어 있는 커밋은 쓰지 않습니다. STEP 3의 서버에는 마이그레이션 계정과 DB를 확인하는 배포 명령이 없습니다.

`CommitSha`에 넣는 커밋은 아래에 모두 맞아야 합니다.

1. dev에 있고, STEP 4 PR의 병합 커밋이거나 그보다 뒤입니다. 처음 구축할 때는 **STEP 4 PR의 병합 커밋**을 씁니다. PR 화면 아래의 `merged commit`에서 SHA를 복사합니다.
2. 그 PR의 자동 검사가 모두 통과했습니다. `Server deploy` 두 개도 포함합니다.
3. 이미 DB가 있으면, 그 DB에 마지막으로 배포한 커밋과 같습니다. 다르면 마이그레이션이 맞지 않아 설치가 실패할 수 있습니다.

로컬에서 확인하는 방법입니다. `git fetch`를 먼저 하고 `<SHA>`를 바꿔 실행합니다. 첫 줄에 파일 이름이, 둘째 줄에 `origin/dev`가 나와야 합니다.

```bash
git ls-tree --name-only <SHA> infra/aws/server/check_migrations.py
git branch -r --contains <SHA>
```

이보다 오래된 커밋이면 서버 스택 생성이 실패하고, `up-deploy`도 거절합니다. 실제로 구축한 날짜와 SHA는 이 표에 적습니다. SHA는 공개해도 됩니다.

| 날짜 | 기준 커밋 | 상태 |
|---|---|---|
| | STEP 4 PR의 병합 커밋 | 아직 구축하지 않음 |

### STEP 3에서 STEP 4로 바꾸기

- **아직 AWS에 만들지 않았으면(지금 상태)**: 할 일이 없습니다. STEP 3과 STEP 4 PR을 차례로 병합하고 위의 기준 커밋으로 처음부터 만듭니다.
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
- 서버가 꺼지면 5초 뒤에 다시 켜지고, 재부팅해도 자동으로 켜집니다. 1시간마다 만료된 세션과 오래된 로그인 실패 기록을 지웁니다.
- 로그는 서버 디스크에 14일 동안 둡니다. CloudWatch 연결은 STEP 9에서 합니다.
- 접근 로그에는 IP, 주소의 `?` 뒤, 쿠키, 브라우저 정보가 남지 않습니다.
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
3. 그래도 켜지지 않으면 서버 스택을 지우고 같은 `CommitSha`로 다시 만듭니다. 서버에는 데이터가 없습니다.

### 확인을 둘로 나눔

| 확인 | 보는 것 | 쓰는 곳 |
|---|---|---|
| `/healthz` | 서버 프로그램이 응답하는지. DB는 보지 않음 | 서버가 켜졌는지 판단 |
| `sudo up-check` | RDS 연결(`verify-full`), 마이그레이션, 실제 API 2개의 상태 코드와 JSON 필드. 리다이렉트는 실패 | 배포를 끝내도 되는지 판단. 사람이 언제든 실행 |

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

1. `up-setup-db`: `up_admin`과 `pilates_migrate`의 비밀번호를 차례로 물어봅니다. 입력해도 화면에 보이지 않습니다. DB `pilates_dev`, 계정 두 개, 테스트 데이터 권한 `dev_test_data`를 만듭니다. 다시 실행해도 데이터는 바뀌지 않습니다. DB 스택을 만든 뒤 바로 실행합니다.
2. `up-deploy dev --migrate`: 기존 마이그레이션으로 표를 만들고, 새 접속 주소를 읽도록 서버를 다시 켭니다.
3. `create_test_data`: 가짜 회원 2명과 테스트용 약관을 만들고 비밀번호를 한 번만 보여 줍니다. Session Manager의 세션 로깅이 꺼져 있을 때 실행합니다.
4. `up-check`: DB와 마이그레이션이 `OK`인지 봅니다. API는 CloudFront를 만든 뒤에 확인됩니다.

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

1. **멈추기**: 서버에서 `sudo systemctl disable --now united-pilates united-pilates-cleanup.timer`를 실행합니다. 더 저장되지 않고, 재부팅해도 켜지지 않습니다.
2. **지금 상태 남기기**: RDS에서 지금 DB의 스냅샷을 만들고 `Available`이 될 때까지 기다립니다.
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
6. **코드 맞추기**: 그 DB를 쓰던 버전을 `sudo up-deploy 커밋_SHA`로 배포합니다. 배포가 DB와 API를 확인하고 서버를 다시 켭니다. `sudo up-deploy --status`가 `OK`인지, 데이터 수가 맞는지 봅니다. 마이그레이션이 더 필요하다고 나오면 버전을 잘못 고른 것입니다.
7. **정리**: 문제가 없으면 `-old` DB의 삭제 방지를 끄고 지웁니다. 지울 때 마지막 스냅샷을 남깁니다. 지우기 전까지 비용이 나옵니다.

이 순서는 AWS 문서로 확인했고 **실제 RDS에서는 아직 해 보지 않았습니다.** 특히 4번 뒤에 CloudFormation이 새 DB를 원래 DB로 보는지는 Change set과 Drift detection으로 확인해야 합니다.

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

## 네트워크

| Subnet | 주소 | 두는 것 | 인터넷으로 나가는 길 |
|---|---|---|---|
| public a, b | `10.20.0.0/24`, `10.20.1.0/24` | NAT Gateway만 | 인터넷 게이트웨이 |
| app a, b | `10.20.10.0/24`, `10.20.11.0/24` | Django 서버 | NAT Gateway. 꺼져 있으면 없음 |
| db a, b | `10.20.20.0/24`, `10.20.21.0/24` | PostgreSQL | 없음 |

| 보안 그룹 | 들어오는 것 | 나가는 것 |
|---|---|---|
| app | 없음. CloudFront에서 오는 요청은 STEP 5에서 추가 | HTTPS(443), 이메일(587), DB(5432) |
| db | app에서 오는 5432만 | 없음 |

SSH(22)는 열지 않습니다. 서버에는 Session Manager로 접속합니다.

## 다음 단계에서 반드시 넣을 설정

아직 만들지 않은 파일입니다. 아래 설정이 모두 있어야 그 단계를 마친 것으로 봅니다.

| 단계 | 파일 | 설정 |
|---|---|---|
| 5 | `04-web.yaml` | 서버의 8000 포트는 CloudFront VPC origin의 보안 그룹(`CloudFront-VPCOrigins-Service-SG`)에서만 받음. 화면용 S3는 이 프로젝트의 CloudFront만 읽을 수 있음(OAC와 버킷 정책) |
| 7 | `05-recordings.yaml` | `DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`, 공개 차단, 저장·전송 암호화, 버전 관리 끔(삭제한 녹음이 남지 않도록) |

- `CloudFront-VPCOrigins-Service-SG`는 VPC origin을 처음 만들 때 AWS가 만듭니다. 그래서 VPC origin을 먼저 만들고, 그다음 업데이트에서 이 그룹만 허용합니다. 그 전에는 서버가 아무 요청도 받지 않습니다.
- DB와 녹음 스택은 종료 방지도 켭니다. 남긴 DB와 버킷은 스택을 지운 뒤에도 비용이 나옵니다.

## 개발 환경에만 적용하는 기준

| 항목 | 개발 환경 | 운영 환경 |
|---|---|---|
| CloudFront와 서버 사이 | AWS 내부망 HTTP. 합성 데이터만 사용 | HTTPS를 적용한 뒤에 배포 |
| 서버·접근·DB 로그 보관 | 14일 | 따로 정함 |
| 관리자 활동 기록(`accounts_adminlog`) | 기존 정책 그대로. 자동으로 지우지 않음 | 기존 정책 그대로 |

실제 회원 정보는 개발 환경에 넣지 않습니다. 운영 기준은 [security.md](../../docs/policies/security.md) 8장을 따릅니다.

## 지우기

만든 순서의 반대로 지웁니다. 다른 스택이 네트워크를 쓰고 있으면 AWS가 삭제를 거절합니다. DB는 스택을 지워도 남으므로, 남은 DB를 RDS 화면에서 따로 지워야 네트워크를 지울 수 있습니다. 비용 알림은 다른 리소스가 모두 없어진 것을 확인한 뒤 마지막에 지웁니다.
