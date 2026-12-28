# AWS 개발 환경

공용 개발 서버를 CloudFormation으로 만드는 파일입니다. 리전은 시드니(`ap-southeast-2`)이고, 이 프로젝트만 쓰는 AWS 계정에 만듭니다.

이 저장소는 공개되어 있습니다. **계정 번호, 이메일, 서버 주소, 비밀 값을 이 폴더에 적지 않습니다.** 필요한 값은 AWS 화면에서만 넣습니다.

## 만드는 순서

| 순서 | 파일 | 스택 이름 | 만드는 것 | 비용 |
|---|---|---|---|---|
| 0 | `00-budget.yaml` | `united-pilates-dev-budget` | 계정 전체의 월 비용 이메일 알림 | 무료 |
| 1 | `01-network.yaml` | `united-pilates-dev-network` | VPC, Subnet, 라우팅, 보안 그룹 | NAT Gateway를 켜기 전까지 무료 |
| 2 | `02-server.yaml` | `united-pilates-dev-server` | Django 서버와 서버의 권한 | 유료. NAT Gateway도 켜야 함 |

DB, 화면, 녹음 저장소는 다음 단계에서 추가합니다.

### AWS 화면에서 만들기

1. AWS에 관리자 권한이 있는 IAM 사용자로 로그인하고 오른쪽 위에서 **Sydney**를 고릅니다. 루트 사용자는 쓰지 않습니다.
2. CloudFormation에서 **Create stack**, **With new resources**를 누르고 파일을 올립니다.
3. 스택 이름과 값을 넣습니다.
   - `00-budget.yaml`: `AlertEmail`에 알림을 받을 이메일
   - `01-network.yaml`: `CreateNatGateway`는 `false` 그대로
   - `02-server.yaml`: 아래 [서버](#서버)에서 준비한 `ImageId`와 `CommitSha`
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

4. 처음 설치할 커밋을 정합니다. 브랜치 이름은 받지 않으므로, 확인한 코드만 설치됩니다. GitHub의 `dev` 커밋 목록에서 **자동 검사가 모두 초록색인 커밋**을 고르고, 40자리 SHA를 복사해 `CommitSha`에 넣습니다. 이 서버 파일이 들어 있는 커밋이어야 합니다. 스택을 업데이트할 때는 바꾸지 않습니다. 코드는 `up-deploy`로 바꿉니다.

만들 때 IAM 리소스를 만든다는 확인란이 나오면 체크합니다. 설치가 끝나고 서버가 응답해야 `CREATE_COMPLETE`가 됩니다. 15분 안에 끝나지 않으면 실패로 처리하고 서버를 지웁니다.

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
| 바로 전 버전으로 되돌리기 | `sudo up-deploy --rollback` |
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
3. `/healthz`의 응답이 정확히 200이 아니면 이전 버전의 코드와 가상환경으로 돌아갑니다. 배포 중에 접속이 끊겨도 같습니다.
4. 전환하는 중에 배포가 강제로 꺼지거나 서버가 재부팅되면 `switching` 파일이 남습니다. 서버가 이 파일을 보고 스스로 이전 버전으로 돌아갑니다. 기록에는 `interrupted`와 `restored`로 남습니다. 성공을 확정한 직후에 꺼졌다면 되돌리지 않고 기록만 마저 남깁니다.
5. 처음 설치에서 실패하면 돌아갈 버전이 없으므로 그 폴더와 `current`를 지웁니다. 원인을 고친 뒤 `sudo up-deploy`에 커밋 SHA를 붙여 다시 실행합니다.

- 배포는 한 번에 하나만 됩니다. 다른 배포가 진행 중이면 바로 거절합니다.
- 같은 커밋 SHA를 배포하면 같은 코드, 같은 패키지(`uv.lock`), 같은 Python([python-version](server/python-version))으로 만들어집니다. 버전마다 `RELEASE` 파일에 커밋 SHA와 Python, uv 버전을 남깁니다.
- 준비나 전환에 실패한 버전의 폴더는 바로 지웁니다. 강제로 꺼져 남은 폴더는 다음 배포를 시작할 때 지웁니다. 성공한 버전은 5개까지 남깁니다. 지운 버전도 커밋 SHA로 다시 만들 수 있습니다.
- `up-deploy`는 DB를 바꾸지 않습니다. 마이그레이션이 있는 배포의 순서와 복구 기준은 STEP 4에서 정합니다. 그 전에는 마이그레이션이 있는 버전을 되돌리지 않습니다.

### 자동 복구가 실패했을 때

`sudo up-deploy --status`의 첫 줄 `State`를 봅니다. 실제로 켜져 있는 프로그램, `current`, 마지막 성공 기록이 모두 같아야 `OK`입니다.

| State | 뜻 | 할 일 |
|---|---|---|
| `OK` | 정상 | 없음 |
| `DEPLOYING, or an interrupted deployment` | 배포 중이거나 끊긴 배포를 처리하는 중 | 1분 뒤 다시 확인 |
| `NOT RUNNING` | 서버가 꺼져 있음 | 로그 확인. 5초마다 다시 켜는 중일 수 있음 |
| `MISMATCH` | 켜진 버전과 기록이 다름 | `sudo up-deploy`에 원하는 커밋 SHA를 붙여 다시 배포 |
| `NEEDS ATTENTION` | 이전 버전으로 되돌리는 것도 실패함 | 아래 순서 |

`NEEDS ATTENTION`이면 까닭, 돌아가야 할 버전, 실행할 명령이 화면에 나옵니다. `united-pilates-recover` 서비스도 `failed`로 남습니다.

1. `sudo journalctl -u united-pilates -n 50`으로 까닭을 봅니다. 이전 버전까지 켜지지 않으면 코드보다 설정(Parameter Store의 값, AWS 권한, 네트워크)이 원인일 때가 많습니다.
2. 원인을 고치고, 화면에 나온 `sudo up-deploy` 명령으로 이전 버전을 다시 배포합니다. 성공하면 이 상태가 풀립니다.
3. 그래도 켜지지 않으면 서버 스택을 지우고 같은 `CommitSha`로 다시 만듭니다. 서버에는 데이터가 없습니다.

### 확인을 둘로 나눔

| 확인 | 보는 것 | 쓰는 곳 |
|---|---|---|
| `/healthz` | 서버 프로그램이 응답하는지. DB는 보지 않음 | 배포의 성공 판단, 자동 되돌리기 |
| `sudo up-check` | RDS 연결(`verify-full`), 마이그레이션, 실제 API 2개의 상태 코드와 JSON 필드. 리다이렉트는 실패 | 배포한 뒤 사람이 확인 |

DB가 잠깐 끊겼다고 정상인 코드를 되돌리지 않도록 나눴습니다. RDS와 CloudFront를 만들기 전에는 `NOT CHECKED`로 나옵니다.

### 실제 AWS에서 확인할 것

설치, 배포, 되돌리기, 강제 종료는 [test_server.sh](server/test_server.sh)가 PR마다 Ubuntu에서 시험합니다. 아래는 AWS에서만 확인할 수 있는 항목입니다. 서버를 처음 만든 날 모두 확인합니다.

- [ ] ARM 확인: `uname -m`이 `aarch64`
- [ ] AWS CLI: `aws --version`이 나오고, 서버가 Parameter Store의 허용한 이름을 읽음
- [ ] 허용하지 않은 이름은 거절: `aws ssm get-parameters --region ap-southeast-2 --names /united-pilates/dev/db/MASTER_PASSWORD`가 `AccessDenied`
- [ ] SSM Agent: `systemctl is-active amazon-ssm-agent`가 `active`이고 Session Manager로 접속됨
- [ ] cfn-signal: `/opt/aws/bin/cfn-signal`이 있고 스택이 `CREATE_COMPLETE`가 됨
- [ ] ARM용 uv, Python, 모든 패키지가 설치됨: `sudo up-deploy --status`에 버전이 나옴
- [ ] `CommitSha`에 넣은 커밋이 설치되고 `sudo up-deploy --status`가 `OK`
- [ ] 전환하는 중에 재부팅해도 이전 버전으로 돌아감
- [ ] 강제 종료(`sudo systemctl kill -s KILL united-pilates`)와 재부팅 뒤에 다시 켜짐
- [ ] `sudo up-deploy dev`와 `sudo up-deploy --rollback`이 됨
- [ ] RDS를 만든 뒤 `sudo up-check`의 DB와 마이그레이션이 `OK`

설치에 실패하면 서버가 지워져 까닭을 볼 수 없습니다. 그때는 스택을 만들 때 **Preserve successfully provisioned resources**를 골라 다시 만들고, EC2의 **Get system log**에서 확인합니다.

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
| 4 | `03-database.yaml` | `DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`, `DeletionProtection: true`, 자동 백업 7일, 저장 암호화, 외부 공개 끔, 서버와 같은 `a` 영역 |
| 5 | `04-web.yaml` | 서버의 8000 포트는 CloudFront VPC origin의 보안 그룹(`CloudFront-VPCOrigins-Service-SG`)에서만 받음. 화면용 S3는 이 프로젝트의 CloudFront만 읽을 수 있음(OAC와 버킷 정책) |
| 7 | `05-recordings.yaml` | `DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`, 공개 차단, 저장·전송 암호화, 버전 관리 끔(삭제한 녹음이 남지 않도록) |

- `CloudFront-VPCOrigins-Service-SG`는 VPC origin을 처음 만들 때 AWS가 만듭니다. 그래서 VPC origin을 먼저 만들고, 그다음 업데이트에서 이 그룹만 허용합니다. 그 전에는 서버가 아무 요청도 받지 않습니다.
- 4단계와 7단계의 스택은 종료 방지도 켭니다. 남긴 DB와 버킷은 스택을 지운 뒤에도 비용이 나옵니다.

## 개발 환경에만 적용하는 기준

| 항목 | 개발 환경 | 운영 환경 |
|---|---|---|
| CloudFront와 서버 사이 | AWS 내부망 HTTP. 합성 데이터만 사용 | HTTPS를 적용한 뒤에 배포 |
| 서버·접근·DB 로그 보관 | 14일 | 따로 정함 |
| 관리자 활동 기록(`accounts_adminlog`) | 기존 정책 그대로. 자동으로 지우지 않음 | 기존 정책 그대로 |

실제 회원 정보는 개발 환경에 넣지 않습니다. 운영 기준은 [security.md](../../docs/policies/security.md) 8장을 따릅니다.

## 지우기

만든 순서의 반대로 지웁니다. 다른 스택이 네트워크를 쓰고 있으면 AWS가 삭제를 거절합니다. 비용 알림은 다른 리소스가 모두 없어진 것을 확인한 뒤 마지막에 지웁니다.
