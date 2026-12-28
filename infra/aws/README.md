# AWS 개발 환경

공용 개발 서버를 CloudFormation으로 만드는 파일입니다. 리전은 시드니(`ap-southeast-2`)이고, 이 프로젝트만 쓰는 AWS 계정에 만듭니다.

이 저장소는 공개되어 있습니다. **계정 번호, 이메일, 서버 주소, 비밀 값을 이 폴더에 적지 않습니다.** 필요한 값은 AWS 화면에서만 넣습니다.

## 만드는 순서

| 순서 | 파일 | 스택 이름 | 만드는 것 | 비용 |
|---|---|---|---|---|
| 0 | `00-budget.yaml` | `united-pilates-dev-budget` | 계정 전체의 월 비용 이메일 알림 | 무료 |
| 1 | `01-network.yaml` | `united-pilates-dev-network` | VPC, Subnet, 라우팅, 보안 그룹 | NAT Gateway를 켜기 전까지 무료 |

서버, DB, 화면, 녹음 저장소는 다음 단계에서 추가합니다.

### AWS 화면에서 만들기

1. AWS에 관리자 권한이 있는 IAM 사용자로 로그인하고 오른쪽 위에서 **Sydney**를 고릅니다. 루트 사용자는 쓰지 않습니다.
2. CloudFormation에서 **Create stack**, **With new resources**를 누르고 파일을 올립니다.
3. 스택 이름과 값을 넣습니다.
   - `00-budget.yaml`: `AlertEmail`에 알림을 받을 이메일
   - `01-network.yaml`: `CreateNatGateway`는 `false` 그대로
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
