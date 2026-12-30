# AWS 인프라와 배포

명령, 넣을 값, 확인 목록은 모두 [infra/aws/README.md](../../infra/aws/README.md)에 있습니다. 이 문서는 전체 그림과 순서를 알려 줍니다.

> **AWS에는 아직 아무것도 만들지 않았습니다.** 파일은 문법 검사, 시험 서버(Ubuntu, PostgreSQL 16), 흉내 낸 CloudFront, S3, SES, CloudWatch로만 확인했습니다. 비용이 나오는 리소스는 승인을 받은 뒤 만듭니다.

## 구성

| 순서 | 파일 | 만드는 것 | 상태 |
|---|---|---|---|
| 0 | `00-budget.yaml` | 월·하루 비용 알림 | 파일 있음, 미검증 |
| 1 | `01-network.yaml` | VPC, Subnet, NAT Gateway(켜고 끌 수 있음), 보안 그룹 | 파일 있음, 미검증 |
| 2 | `02-server.yaml` | Django 서버 EC2 1대와 권한 | 파일 있음, 미검증 |
| 3 | `03-database.yaml` | RDS PostgreSQL 16 | 파일 있음, 미검증 |
| 4 | `04-web.yaml` | 회원·관리자 CloudFront, 서버로 가는 길, 화면용 S3 | 파일 있음, 미검증 |
| 5 | `05-recordings.yaml` | 녹음용 비공개 S3와 서버 권한 | 파일 있음, 미검증 |
| 6 | `06-email.yaml` | 이메일 발신 주소(SES)와 서버 권한 | 파일 있음, 미검증 |
| 7 | `07-monitoring.yaml` | 장애 알림(SNS 이메일, 알람 14개), 서버 로그, 서버 권한 | 파일 있음, 미검증 |

**인터넷에서는 CloudFront로만 서버에 접속할 수 있습니다.** `04-web.yaml`을 만들고 보안 그룹까지 연결하기 전에는 접속할 길이 없습니다. 서버 관리는 Session Manager로 합니다.

## 이렇게 만든 이유

| 선택 | 이유 |
|---|---|
| CloudFormation | 같은 환경을 다른 계정에도 다시 만들 수 있음 |
| 스택을 나눔 | 서버를 지우고 다시 만들어도 DB와 네트워크는 그대로 |
| 서버에 데이터를 두지 않음 | 서버가 고장 나면 고치지 않고 다시 만들면 됨 |
| NAT Gateway를 켜고 끌 수 있음 | 필요하지 않을 때 비용을 멈춤 |
| SSH 대신 Session Manager | 열린 포트와 접속 키가 없음 |
| 비밀 값을 Parameter Store에 저장 | 서버 디스크와 GitHub에 남지 않음. 서버는 정해진 이름만 읽을 수 있음 |
| 스택을 지워도 RDS와 녹음 버킷은 남음 | 실수로 데이터를 잃지 않음. 대신 비용이 계속 나옴 |
| 서버를 뗐다 붙이는 값(`ConnectServer`) | AWS는 CloudFront가 쓰는 서버를 바꾸지 못하게 함. 떼면 사이트 주소를 그대로 두고 서버를 다시 만들 수 있음 |
| 화면은 `index.html` 하나만 바꿔서 배포 | 서로 다른 버전의 파일이 섞이지 않고, 되돌리기도 한 번에 끝남 |
| 녹음은 S3 버킷 하나를 DB 하나만 씀 | 다른 DB가 멀쩡한 녹음을 모르는 파일로 보고 지우지 않게 함 |
| 이메일은 SMTP 대신 IAM 역할로 SES를 부름 | 보관하고 바꿔야 할 비밀번호가 없음. 보내는 주소와 받는 주소도 권한으로 제한할 수 있음 |
| 개발에서 받는 사람을 세 곳(서버, IAM, Sandbox)에서 제한 | 하나를 잘못 설정해도 실제 회원에게 메일이 가지 않음 |
| 서버의 종류를 `APP_ENV` 하나로 정하고, 없거나 틀리면 막음 | 다른 설정으로 짐작하면 빠뜨렸을 때 개발 서버를 운영으로 볼 수 있음 |
| 개발 서버의 Google 로그인은 허용 목록으로 제한 | Google의 "테스트" 상태는 이 서비스의 접속을 막지 못함. 목록은 Parameter Store에만 두고 DB는 바꾸지 않음 |
| 예전 버전이 읽는 이름을 서버 권한에 남김 | 권한이 하나라도 없으면 예전 버전으로 되돌릴 수 없음 |
| Google에서 돌아올 주소는 웹 스택이 만듦 | CloudFront 주소를 손으로 옮기다 틀리지 않음 |
| 모니터링은 직접 만든 스크립트 하나와 알람 14개만 | 정리와 배포 상태는 AWS가 알 수 없어 직접 확인해야 함. 새 패키지가 없고 무료 범위에 거의 맞음. 나머지 이유는 [모니터링](../../infra/aws/README.md#이렇게-만든-이유-1) |
| 버전마다 폴더를 따로 만들고 링크만 바꿈 | 새 버전이 실패하면 바로 이전 버전으로 돌아감 |

## 처음 만들기

1. 이 프로젝트만 쓰는 AWS 계정을 준비하고 리전을 시드니로 고릅니다.
2. 비용 알림, 네트워크 순서로 스택을 만듭니다.
3. Parameter Store에 비밀 값을 넣고 NAT Gateway를 켭니다.
4. 기준 커밋으로 서버 스택을 만듭니다.
5. DB 스택을 만들고 `up-setup-db`, `up-deploy dev --migrate`를 실행합니다.
6. CloudFront 스택을 만들고, AWS가 만든 보안 그룹의 번호를 넣어 한 번 더 업데이트합니다. 서버를 다시 켭니다.
7. `deploy_web.py`로 회원 화면과 관리자 화면을 배포하고 `check_web.py`로 확인합니다.
8. 녹음 스택을 만들고 `check_recording_storage`로 확인합니다.
9. Google Cloud에 돌아올 주소를 등록하고 ID와 비밀 값을 Parameter Store에 넣습니다. 로그인할 시험용 계정의 목록도 함께 넣습니다.
10. 이메일 스택을 만들고 주소를 인증한 뒤 `sendtestemail`로 확인합니다.
11. 모니터링 스택을 만들고 확인 메일의 링크를 누릅니다.
12. `infra/aws/README.md`의 확인 목록을 모두 확인합니다.

단계마다 넣을 값과 명령은 [만드는 순서](../../infra/aws/README.md#만드는-순서), [서버](../../infra/aws/README.md#서버), [DB](../../infra/aws/README.md#db), [CloudFront](../../infra/aws/README.md#cloudfront), [화면 배포](../../infra/aws/README.md#화면-배포), [녹음](../../infra/aws/README.md#녹음), [Google 로그인](../../infra/aws/README.md#google-로그인), [이메일](../../infra/aws/README.md#이메일), [모니터링](../../infra/aws/README.md#모니터링)을 봅니다. 순서를 바꾸면 서버 설치가 실패할 수 있습니다.

## 새 버전 배포

자동 배포는 없습니다. dev에 병합하고 자동 검사가 통과한 뒤, 서버에 접속해 직접 실행합니다.

| 할 일 | 명령 |
|---|---|
| 배포 | `sudo up-deploy dev` |
| 마이그레이션이 있는 배포 | `sudo up-deploy dev --migrate` |
| 상태 보기 | `sudo up-deploy --status` |
| DB와 API 확인 | `sudo up-check` |
| 바로 전 버전으로 되돌리기 | `sudo up-deploy --rollback` |

```text
새 폴더에 설치 → 설정 확인 → 마이그레이션 → 버전 전환 → /healthz → DB·마이그레이션·API 확인 → 완료
                                                    └ 실패하면 이전 버전으로 복구
```

- 되돌려도 DB는 되돌리지 않습니다. 이전 코드가 바뀐 DB를 쓸 수 없으면 자동으로 되돌리지 않고 멈춥니다. 이때는 [operations.md](operations.md)를 봅니다.
- 화면(React)은 서버와 따로 배포합니다. 서버를 먼저, 화면을 나중에 합니다.

| 화면 | 명령 (AWS CloudShell) |
|---|---|
| 회원 화면 배포 | `python3 infra/aws/deploy_web.py member <커밋 SHA>` |
| 관리자 화면 배포 | `python3 infra/aws/deploy_web.py admin <커밋 SHA>` |
| 이력, 되돌리기 | 사이트 이름 뒤에 `--history`, `--rollback <버전>` |

## 자동 검사

| 파일 | 확인하는 것 |
|---|---|
| `.github/workflows/test.yml` | 백엔드 테스트(녹음은 로컬 폴더와 가짜 S3 둘 다), 빠진 마이그레이션, 화면의 lint·테스트·빌드, AWS 파일의 테스트 |
| `.github/workflows/production.yml` | 운영과 같은 설치와 설정 검사, 서버 명령의 단위 테스트 |
| `.github/workflows/server.yml` | 설치, 배포, 되돌리기, 강제 종료, DB 계정, 마이그레이션. 서버 파일, 마이그레이션, `uv.lock`이 바뀐 PR에서만 |

세 검사 모두 AWS에 연결하지 않고 실제 비밀 값도 쓰지 않습니다.

## 비용

NAT Gateway, EC2, RDS는 켜져 있는 시간만큼 비용이 나옵니다. 항목별 금액은 [infra/aws/README.md](../../infra/aws/README.md)에 있습니다.

### 멈추거나 지워도 남는 비용

**"중지"는 비용을 0으로 만들지 않습니다.** 스택을 지워도 일부러 남긴 리소스가 있습니다.

| 한 일 | 멈추는 비용 | 계속 나오는 비용 | 완전히 없애려면 |
|---|---|---|---|
| EC2 중지 | 서버 사용 시간 | 서버 디스크(20GB). NAT Gateway는 따로 계속 나옴 | 서버 스택 삭제. 디스크도 함께 지워짐 |
| NAT Gateway 끄기(`CreateNatGateway=false`) | NAT Gateway, 공인 IP | 없음 | 스택이 공인 IP까지 지웠는지 확인. 화면에서 NAT Gateway만 지우면 공인 IP 비용이 남음 |
| RDS 중지 | DB 사용 시간 | 저장 공간, 백업과 스냅샷. **7일 뒤 자동으로 켜져 사용 시간 비용도 다시 나옴** | 아래 RDS 삭제 |
| DB 스택 삭제 | 없음 | **RDS 전체.** 데이터를 지키려고 남기게 설정함 | RDS 화면에서 삭제 방지를 끄고 DB를 삭제 |
| RDS 삭제 | DB와 저장 공간 | 마지막 스냅샷, 직접 만든 스냅샷, 남기기로 고른 자동 백업 | 필요 없는 스냅샷과 남은 백업을 직접 삭제 |
| DB 복원 | 없음 | 새 DB와 예전 DB(`-old`) 두 개의 비용 | 확인한 뒤 예전 DB 삭제 |
| CloudFront 스택 삭제 | CloudFront, 화면용 S3 | 없음. S3에 파일이 남아 있으면 삭제가 실패하고 저장 비용이 계속 나옴 | S3 파일을 먼저 지우고 스택 삭제 |
| 녹음 S3 스택 삭제 | 없음 | 버킷과 파일의 저장 비용. 남기게 설정함 | 파일을 지우고 버킷 삭제. 되살릴 수 없음 |
| 모니터링 스택 삭제 | 지표, 알람, 로그 | 없음. 로그 그룹도 함께 지워짐 | 할 일 없음 |

- 지운 달에도 그때까지 쓴 비용과 세금은 청구됩니다. 비용 알림은 리소스를 멈추지 않고, 하루 정도 늦을 수 있습니다.
- **삭제한 뒤 확인**: EC2(인스턴스, 볼륨, 스냅샷, 탄력적 IP), VPC(NAT Gateway), RDS(DB, 스냅샷, 자동 백업), S3, CloudWatch 로그 그룹을 시드니 리전에서 봅니다. `python3 infra/aws/check_resources.py`가 S3를 뺀 나머지를 한 번에 보여 줍니다. 며칠 뒤 Billing 화면에서 비용이 멈췄는지도 봅니다.
- 스냅샷과 백업을 지우면 데이터를 되살릴 수 없습니다. 필요한 데이터가 없는지 먼저 확인합니다.

AWS 문서: [RDS 중지](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_StopInstance.html), [RDS 삭제](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_DeleteInstance.html), [EC2 종료 뒤의 비용](https://repost.aws/knowledge-center/ec2-billing-terminated)

## 다른 계정으로 옮길 때

새 계정에서 위 "처음 만들기"를 그대로 하면 됩니다. 파일에는 계정 번호나 주소가 들어 있지 않습니다. 다만 아래는 따로 해야 합니다.

- 비밀 값은 옮기지 않고 새로 만듭니다. `OTP_ENCRYPTION_KEYS`를 새로 만들면 관리자는 모두 OTP를 다시 등록합니다.
- Google 로그인은 새 주소를 Google Cloud에 등록합니다. 이메일은 새 계정에서 주소를 다시 인증하고, 운영 사용 승인도 다시 받습니다.
- 데이터를 옮기는 방법은 정하지 않았습니다. 개발 DB에는 테스트 데이터만 있으므로 옮기지 않습니다.
- 지금 파일은 개발 환경(`dev`) 전용입니다. 운영용은 HTTPS 구간, 백업 기간, 여러 대 구성을 정한 뒤 따로 만듭니다.
