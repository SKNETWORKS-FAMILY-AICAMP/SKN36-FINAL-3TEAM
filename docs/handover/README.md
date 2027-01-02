# 인수인계 문서

처음 보는 사람이 시스템을 이해하고, 실행·배포·유지보수할 수 있게 정리한 문서입니다. 실제 코드에 있는 것만 적습니다.

정책과 자세한 설정값은 기존 문서에 있습니다. 여기서는 겹쳐 적지 않고 어디를 볼지 알려 줍니다. 내용이 서로 다르면 **동작은 코드**, **기준은 정책 문서**를 따릅니다.

## 무엇을 찾나요?

| 찾는 것 | 문서 |
|---|---|
| 전체 구성, 요청이 지나가는 길, 폴더 | [architecture.md](architecture.md) |
| 기능별 구현 범위, 설계 이유, 코드 위치, 데이터 흐름 | [features.md](features.md) |
| 테이블, DB 계정과 권한, 마이그레이션 | [database.md](database.md) |
| AWS 구성, 만드는 순서, 배포 | [aws.md](aws.md) |
| 적용한 보안과 확인하는 방법 | [security.md](security.md) |
| 정기 작업, 업데이트, 장애가 났을 때 | [operations.md](operations.md) |
| 남은 작업, 확인하지 않은 것 | [remaining.md](remaining.md) |

## 읽는 순서

- **개발자**: architecture → [backend/README.md](../../backend/README.md)와 [frontend/README.md](../../frontend/README.md)로 로컬 실행 → 맡은 기능의 features → database
- **서버 담당자**: architecture → aws → security → operations
- **인수받는 사람**: remaining → architecture → operations → security

## 상태 표시

| 표시 | 뜻 |
|---|---|
| 구현됨 | 코드가 있고 자동 테스트나 개발 환경에서 확인함. 실제 서비스에서 확인했다는 뜻은 아님 |
| 개발용 | 로컬이나 테스트 DB에서만 동작함. 실제 회원은 쓸 수 없음 |
| 미검증 | 코드나 설정은 있지만 실제 서비스(AWS, Google, 이메일 등)에서 확인하지 않음 |
| 없음 | 아직 만들지 않음 |

## 지금 상태 요약

| 영역 | 상태 |
|---|---|
| 로그인, 동의, 마이페이지, 탈퇴 요청, 관리자 로그인·회원 조회 | 구현됨 |
| FAQ, 문의, 콘텐츠 등록·목록·검색 | 구현됨 |
| 녹음 제출, 평가 결과, 다시 분석 | 개발용. 평가 결과는 가짜 값 |
| 콘텐츠 영상, 자막, 영어 스크립트 | 구현됨. Neo4j가 있어야 함 |
| 녹음, 확인, 분석, 피드백 화면 | 화면과 이동만 있음. 마이크와 평가는 연결 전 |
| 마이크 녹음, 실제 STT·AI 평가 | 없음 |
| 챗봇 | 개발용. 배포 서버에서는 503 |
| Google 로그인, 이메일 발송(SES) | 코드와 AWS 파일 있음. 실제 Google과 SES는 미검증 |
| AWS 네트워크, 서버, DB, CloudFront, 화면 배포, 녹음 S3 | 파일과 명령만 있음. **AWS에 아직 만들지 않음** |
| 모니터링과 알림 | 파일과 명령만 있음. 개발용 기준. **AWS에 아직 만들지 않음** |

**서비스를 공개하기 전에** 실제 약관 등록과 UP 회원 등록이 반드시 필요합니다. 이것과 나머지 목록은 [remaining.md](remaining.md)에 있습니다.

## 마지막 검증

문서의 내용을 코드와 대조한 날짜와 기준 커밋입니다.

| 문서 | 검증 날짜 | 기준 커밋 | 확인한 방법 |
|---|---|---|---|
| [architecture.md](architecture.md) | 2026-12-29 | `6f217a4` + SES | 폴더, 설정, AWS 파일을 코드와 대조 |
| [features.md](features.md) | 2026-12-29 | `6f217a4` + SES | 바뀐 녹음, 동의, 콘텐츠를 코드와 대조, 자동 테스트. 나머지는 `681aba9` 기준 |
| [database.md](database.md) | 2026-12-31 | `c865463` + DB 주석 | 한글 주석만 PostgreSQL 16의 실제 테이블과 대조. 나머지는 2026-12-28 `681aba9` 기준 |
| [aws.md](aws.md) | 2026-12-30 | `a434f58` + 모니터링 | 파일 대조, 시험 서버에서 설치·배포·복구와 상태 전송, 흉내 낸 CloudFront, S3, SES, CloudWatch. **실제 AWS는 미검증** |
| [security.md](security.md) | 2026-12-30 | `a434f58` + 모니터링 | 바뀐 부분을 코드와 대조, 자동 테스트. **실제 환경은 미검증** |
| [operations.md](operations.md) | 2026-12-30 | `a434f58` + 모니터링 | 명령을 코드와 대조, 시험 서버에서 배포 복구, 정기 정리, 상태 확인. **실제 AWS는 미검증** |
| [remaining.md](remaining.md) | 2026-12-30 | `a434f58` + 모니터링 | 코드의 `TODO`, README, 정책 문서와 대조 |

- `6f217a4` + SES: 그 커밋에 SES 이메일을 더한 코드입니다. 추가한 파일은 `infra/aws/06-email.yaml`, `backend/accounts/ses.py`, `google_access.py`, `environment.py`입니다.
- `a434f58` + 모니터링: 그 커밋에 `infra/aws/07-monitoring.yaml`, `server/monitor.py`, `check_resources.py`를 더한 코드입니다.
- `681aba9`의 전체 SHA: `681aba9e9726ee074bdcc3e9aa8d48d01f8c5e0d`. 이 커밋에서 GitHub의 자동 검사(백엔드, 화면, 운영 설정, 서버 배포, DB)가 모두 통과했습니다.
- 그 뒤에 바뀐 것을 보려면 저장소에서 `git log --oneline a434f58..origin/dev`를 실행합니다.

## 이 문서를 고칠 때

개발 단계나 기능이 끝나면 **같은 PR에서** 관련 문서를 고칩니다.

| 바뀐 것 | 고칠 문서 |
|---|---|
| 기능, API, 화면 | features.md, remaining.md, 위의 요약 |
| 모델, 마이그레이션, DB 권한 | database.md |
| `infra/aws`, 배포 방법 | aws.md, operations.md |
| 로그인, 권한, 비밀 값, 로그 | security.md |
| 실제 환경에서 확인한 항목 | remaining.md에서 지우고 해당 문서의 "미검증"을 고침 |

- 고친 문서는 위 "마지막 검증"의 날짜와 기준 커밋도 바꿉니다. 기준 커밋은 대조한 코드가 들어 있는 커밋입니다. 다시 확인하지 않은 문서의 줄은 그대로 둡니다.
- 자동 테스트가 통과한 것만으로 "미검증"을 지우지 않습니다. 실제 환경에서 확인한 뒤에 지웁니다.
- 다른 담당 기능은 코드에 있는 범위만 적고, 정해지지 않은 것을 정해진 것처럼 쓰지 않습니다.
- 이 저장소는 공개되어 있습니다. 비밀 값, 계정 번호, 이메일, 서버 주소, 실제 회원 정보, 교재 내용, 사람 이름과 일정, 계약 내용은 적지 않습니다.
