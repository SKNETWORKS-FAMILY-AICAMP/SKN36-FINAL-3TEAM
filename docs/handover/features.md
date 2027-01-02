# 기능별 구현 내용

기능마다 되는 것, 설계 이유, 코드 위치, 데이터 흐름을 적습니다. API의 요청·응답은 [api.md](../policies/api.md), 상태 표시의 뜻은 [README.md](README.md)에 있습니다.

코드 위치의 `backend/`와 `frontend/`는 저장소의 폴더입니다. 테스트는 각 기능 폴더의 `test_*.py`, `tests.py`, `*.test.ts(x)`에 있습니다.

| 기능 | 상태 | 담당 역할 | 주요 코드 |
|---|---|---|---|
| [회원 로그인과 세션](#회원-로그인과-세션) | 구현됨. Google은 미검증 | 회원·기록 | `backend/accounts`, `frontend/src/session` |
| [동의](#동의) | 구현됨. 실제 약관은 없음 | 회원·기록 | `backend/accounts/consents.py`, `frontend/src/pages/terms` |
| [마이페이지와 연습 기록](#마이페이지와-연습-기록) | 구현됨 | 회원·기록 | `backend/practice/records.py`, `frontend/src/pages/my` |
| [녹음 제출과 평가](#녹음-제출과-평가): 상태와 결과 저장 | 개발용 | 회원·기록 | `backend/practice/attempts.py`, `rubric.py` |
| [녹음 제출과 평가](#녹음-제출과-평가): 녹음 파일, STT, 평가 | 파일 처리는 개발용(S3는 미검증). STT와 평가는 없음 | 녹음·AI 평가. S3 공통 설정은 회원·기록 | `backend/practice/recordings.py`, `audio.py`, `storage.py`, `s3.py` |
| [탈퇴](#탈퇴) | 요청과 취소만 구현됨. 실제 삭제는 없음 | 회원·기록. 녹음과 문의를 지우는 기능은 각 담당 | `backend/accounts/deletion.py`, `deletion_code.py` |
| [관리자 로그인과 회원 조회](#관리자-로그인과-회원-조회) | 구현됨 | 회원·기록 | `backend/accounts/admin_*.py`, `frontend/admin` |
| [콘텐츠](#콘텐츠) | 구현됨. Neo4j가 있어야 함 | 공통·콘텐츠 | `backend/contents/catalog.py`, `admin_catalog.py`, `member_catalog.py` |
| [FAQ와 문의](#faq와-문의) | 구현됨 | 공통·콘텐츠 | `backend/contents/faq.py`, `admin_faq.py`, `backend/inquiries` |
| [챗봇과 교재 검색](#챗봇과-교재-검색) | 개발용 | 공통·콘텐츠 | `backend/contents/member_chat.py`, `frontend/src/features/chatbot` |
| [화면 공통](#화면-공통) | 구현됨 | 정책의 담당 표에 없음 | `frontend/src/app`, `components`, `services` |
| [AWS 서버와 배포](aws.md) | 파일만 있음, 미검증 | 정책의 담당 표에 없음 | `infra/aws` |

담당 역할은 [backend.md](../policies/backend.md) 2장의 구분을 따릅니다. 그 표는 아직 추천(🟡) 상태입니다. 다른 역할의 코드나 테이블을 고칠 때는 그 담당과 먼저 협의합니다.

## 회원 로그인과 세션

**되는 것**: 발급받은 ID와 비밀번호로 로그인, Google 로그인과 가입, 로그아웃, 언어 변경, 실패 횟수 제한

| 설계 | 이유 |
|---|---|
| 세션을 DB에 저장하고 브라우저에는 번호만 둠 | 로그아웃과 탈퇴를 모든 기기에 바로 적용 |
| 로그인 시각을 세션에 저장 | 계속 써도 1년이 지나면 다시 로그인하게 함 |
| 비밀번호를 확인하기 **전에** 시도 횟수를 저장 | 요청을 동시에 많이 보내도 정한 횟수를 넘지 못함 |
| Google 회원은 고유 번호로만 찾음 | 이메일이 같아도 다른 사람의 계정과 합쳐지지 않음 |
| allauth는 Google 토큰 확인에만 사용 | 가입, 비밀번호 재설정 같은 쓰지 않는 주소가 열리지 않음 |

| 코드 | 하는 일 |
|---|---|
| `backend/accounts/views.py`, `auth.py` | 로그인 API, 세션 시작·종료, 회원 권한 |
| `backend/accounts/google.py` | Google 로그인과 가입 |
| `backend/accounts/google_access.py`, `environment.py` | 개발 서버에서 허용한 계정만 받기, 개발과 운영의 구분 |
| `backend/accounts/login_limits.py` | 실패 횟수 제한 |
| `backend/config/sessions.py` | 세션 저장 방식, 회원·관리자 쿠키 분리 |
| `frontend/src/session` | 로그인 상태 확인과 화면 이동 |
| `frontend/src/pages/login`, `services/api/auth.ts` | 로그인 화면과 API 호출 |

```text
로그인 화면 → POST /auth/login → 횟수 확인 → 비밀번호 확인 → 세션 저장
          → GET /auth/session → 동의 필요 / 탈퇴 중 / 회원 화면으로 이동
```

- Google 가입은 약관에 동의할 때까지 회원을 만들지 않습니다. 이름과 이메일은 서버 세션에만 잠시 둡니다.
- UP 회원(발급받은 ID로 로그인하는 회원)을 DB에 등록하는 기능은 없습니다. 지금은 가짜 회원을 만드는 `create_test_data`만 있습니다. **서비스 공개 전 필수 작업**입니다([remaining.md](remaining.md#서비스-공개-전-필수-작업)).
- 기준: [security.md](../policies/security.md) 1장

## 동의

**되는 것**: 약관·개인정보 동의, 녹음 동의와 철회, 문구 버전 관리, 새 버전이 나오면 다시 받기

| 설계 | 이유 |
|---|---|
| 문구를 버전으로 저장하고 고칠 수 없게 DB가 막음 | 회원이 어떤 문구에 동의했는지 나중에도 확인 |
| 동의를 덮어쓰지 않고 새 줄로 추가 | 동의와 철회의 이력이 남음 |
| 바뀐 정도를 `wording`과 `material`로 나눔 | 중요한 변경일 때만 진행 중인 분석을 멈춤 |
| 서버의 기본 권한이 동의한 회원 | 화면을 거치지 않고 API를 불러도 막힘 |

| 코드 | 하는 일 |
|---|---|
| `backend/accounts/consents.py` | 유효한 동의 확인, 저장, 철회 |
| `backend/accounts/models.py` | `ConsentVersion`, `ConsentRecord` |
| `frontend/src/pages/terms`, `pages/record/RecordingConsent.tsx` | 동의 화면 |
| `frontend/src/pages/settings/RecordingConsentCard.tsx` | 녹음 동의 철회 |

- 문구가 DB에 없으면 동의 API가 503이고, 회원은 로그인 뒤 진행할 수 없습니다. 실제 문구를 등록하는 화면이나 명령은 없습니다. **서비스 공개 전 필수 작업**입니다([remaining.md](remaining.md#서비스-공개-전-필수-작업)).
- 기준: [security.md](../policies/security.md) 4장, [database.md](../policies/database.md) 4장

## 마이페이지와 연습 기록

**되는 것**: 최고·최근·최근 5회 평균 점수, 최근 12주 활동(잔디), 연속 일수, 이어서 하기, 기록 목록, 보관한 내 녹음 듣기

| 설계 | 이유 |
|---|---|
| 점수와 활동을 저장하지 않고 조회할 때 계산 | 기록과 값이 어긋나지 않음 |
| 날짜는 UTC로 저장하고 `Australia/Sydney`로 집계 | 서머타임이 있어도 하루의 경계가 맞음 |
| 남의 기록과 없는 기록에 똑같이 404 | 기록이 있는지도 알 수 없음 |
| 재생할 때마다 서버가 로그인, 탈퇴, 동의 철회를 확인하고 소리를 보냄 | 이미 받은 재생 주소도 철회나 로그아웃 뒤에 바로 막힘. 철회 중 재생 차단은 기관 승인 전의 임시 기준 |
| 철회, 로그아웃, 탈퇴 요청을 하면 화면이 소리를 멈추고 비움. 다른 탭도 같음 | 서버는 브라우저가 이미 받은 소리를 멈출 수 없음 |

| 코드 | 하는 일 |
|---|---|
| `backend/practice/records.py` | 점수, 활동, 목록 계산. 쪽 나누기는 관리자 목록과 함께 `config/api.py`의 `make_page()` 사용 |
| `backend/practice/views.py` | `DashboardView`, `AttemptsView`, `RecordingUrlView`(재생 주소), `RecordingView`(소리) |
| `frontend/src/pages/my` | 마이페이지와 기록 화면. 재생은 `useRecordingPlayer.ts`. 기록을 눌러 피드백 화면으로 가는 링크는 Mock에서만 있음(`feedback/path.ts`의 `feedbackOpen`) |
| `frontend/src/session/stopSound.ts` | 소리 멈추기, 다른 탭에 알리기. **녹음을 재생하는 화면을 새로 만들면 `onStopSound`를 연결** |

기준: [database.md](../policies/database.md) 6장

## 녹음 제출과 평가

**개발용입니다.** 테스트 DB의 테스트 회원만 제출할 수 있고 나머지는 404입니다. 평가 결과는 `run_test_evaluation` 명령이 만드는 가짜 값입니다. 큐잉 연습 화면은 시작부터 피드백까지 있지만 **마이크와 평가는 연결하지 않았습니다.** 화면은 시간만 재고 안내 문구를 보여 주며, 배포한 사이트에서는 확인 화면까지만 가고 제출하지 않습니다.

| 설계 | 이유 |
|---|---|
| 제출과 분석을 나누고 상태로 연결 | 분석이 오래 걸려도 화면 요청이 끝남 |
| 화면이 제출마다 요청 번호를 보냄 | 두 번 눌러도 연습이 하나만 생김 |
| 분석할 때마다 실행 번호를 올림 | 늦게 온 예전 결과를 저장하지 않음 |
| 외부로 보내기 직전과 저장 직전에 동의를 다시 확인 | 분석 중에 철회하거나 탈퇴하면 멈춤 |
| 종합 점수는 서버가 계산 | 평가 모델이 바뀌어도 계산 방법이 같음 |
| 상태와 점수는 `attempts.py`에서만 변경 | 확인을 빠뜨리는 길이 생기지 않음 |
| 보관할 녹음은 복사를 확인하고 DB를 바꾼 뒤 임시 파일을 지움 | 어디에서 멈춰도 녹음이 남음 |
| S3에서는 같은 이름을 덮어쓰지 않음 | 동시에 저장해도 기존 녹음이 사라지지 않음 |
| Save를 고른 녹음은 처음부터 `saving/`에 저장 | 옮기지 못한 채 시간이 지나도 S3의 7일 규칙에 지워지지 않음 |
| 버킷이 지금 DB의 것이 아니면 저장, 재생, 정리를 모두 멈춤 | DB를 복원하거나 잘못 연결해도 녹음을 잃거나, 막은 녹음이 다시 열리지 않음 |

| 코드 | 하는 일 |
|---|---|
| `backend/practice/attempts.py` | `submit`, `start`, `send`, `save_result`, `retry`, `fail_late`, `stop_all` |
| `backend/practice/rubric.py` | 평가 항목, 비중, 횟수·시간 제한. 모두 확정 전의 제안 값 |
| `backend/practice/audio.py` | 형식, 크기, 길이(최대 120초) 확인 |
| `backend/practice/recordings.py` | 저장, 이동, 삭제, 정리할 녹음 찾기, 재생 |
| `backend/practice/storage.py`, `s3.py` | 저장소 고르기, 로컬 폴더, S3. 오류를 파일 없음, 권한, 장애로 구분 |
| `backend/practice/bucket_owner.py` | 버킷과 DB가 맞는지 확인 |
| `clear_recordings`, `check_recording_storage` 명령 | 정리, 실제 S3 확인 |
| `frontend/src/services/api/practice.ts`, `pages/dev/AttemptPanel.tsx` | API 호출, 개발용 확인 화면 |
| `frontend/src/pages/record/connected.ts` | 마이크와 평가를 연결했는지 적는 곳. 둘 다 `false` |
| `frontend/src/pages/record/useRecorder.ts` | 녹음 상태와 시간. 지금은 타이머만 있고, 마이크 녹음으로 바꿀 곳 |
| `frontend/src/pages/record/useSubmitAttempt.ts` | 제출, 동의가 바뀌었을 때 처리. 결과를 모르면 같은 요청 번호와 같은 저장 선택으로만 다시 보냄 |
| `frontend/src/pages/record`의 `RecorderView.tsx`, `ReviewView.tsx` | 녹음과 확인 화면. 모양만 맡고 API를 부르지 않음 |
| `frontend/src/pages/feedback` | 분석 중, 결과, 잘 안 들림, 실패 화면. 상태를 다시 묻는 일은 `useAttempt.ts`. 결과 조회는 시험 회원만 되므로 실제 서버에서는 조회하지 않고 연습 기록으로 안내함. 여는 곳은 `path.ts` |
| `frontend/src/app/useFocusMode.ts` | 녹음과 분석 중에 메뉴, 검색, 챗봇을 숨김. 상단에 동작 이름을 넣는 `useHeaderTitle`도 있음 |

```text
제출 → 동의·형식 확인 → 임시 저장 → queued
     → start: processing → send: 외부 AI 호출 → save_result: completed / deferred / failed
     → 녹음 보관 또는 삭제
```

**정식 제출 API를 만들 때**: 회원의 저장 선택을 `recordings.hold()`와 `attempts.submit()`에 **같은 `save_original` 값**으로 넘깁니다.

```python
save_original = ...  # 회원의 선택. Save면 True, Feedback only면 False
with recordings.hold(file, save_original=save_original) as upload, auth.lock_request(self):
    attempt = attempts.submit(request.user, upload, save_original=save_original, ...)
```

- `hold()`는 이 값으로 폴더를 고르고, `submit()`은 DB에 저장합니다. 다르면 Save를 고른 녹음이 7일 뒤 지워지는 폴더에 들어갈 수 있습니다.
- 값이 다르면 `submit()`이 `ValueError`로 멈추고 파일과 연습을 남기지 않습니다. 회원에게는 500이 나가므로 화면을 연결하기 전에 두 선택을 모두 시험합니다.
- 예는 `backend/practice/views.py`의 `AttemptsView`에 있습니다.

**녹음 최대 길이를 바꿀 때**: 아래를 함께 고칩니다. 하나만 바꾸면 서버가 받은 녹음을 DB가 거절하거나 화면과 서버의 기준이 달라집니다.

| 위치 | 값 |
|---|---|
| `backend/practice/audio.py` | `MAX_MS`. 서버 검증과 `models.py`의 DB 제약이 함께 씀 |
| `backend/practice/migrations/` | `makemigrations practice`로 새 파일 추가. 빠뜨리면 자동 검사가 실패 |
| `frontend/src/types/practice.ts` | `MAX_RECORDING_SECONDS`. Mock, 개발 화면, 녹음 화면이 씀 |
| 정책 문서 | [backend.md](../policies/backend.md) 7장, [frontend.md](../policies/frontend.md) 7장 등 |

**실제 STT와 AI 평가를 붙일 때**: 고른 STT가 120초 녹음을 한 번에 받는지 먼저 확인합니다. 분석 작업이 `start()`, `send()`, `save_result()`를 차례로 부릅니다. 점수나 상태를 DB에 직접 쓰지 않습니다. 함수의 역할과 상태는 [backend.md](../policies/backend.md) 6장에 있습니다.

없는 것: 실제 STT·평가, 분석을 실행할 도구, 전사문 테이블, `fail_late()`를 부르는 정기 작업. S3는 코드가 있고 실제 AWS에서는 미검증입니다. 만들고 확인하는 방법은 [infra/aws/README.md](../../infra/aws/README.md#녹음)에 있습니다.

## 탈퇴

**되는 것**: 본인 확인(비밀번호 또는 이메일 코드), 탈퇴 요청, 모든 기기 로그아웃, 취소, 관리자의 요청 조회

**데이터는 지워지지 않습니다.** 보관 기준이 승인되지 않아 삭제 시작 API는 항상 거절합니다.

| 설계 | 이유 |
|---|---|
| 요청하고 7일 뒤부터 삭제할 수 있음. DB도 확인 | 잘못 누른 요청을 되돌릴 시간 |
| 회원 정보를 바꾸는 기능은 모두 같은 회원 줄을 잠금 | 탈퇴와 다른 변경이 겹쳐도 하나씩 처리 |
| 이메일 코드를 회원, 세션과 합친 해시로 저장 | DB를 봐도 코드를 알 수 없고 다른 기기에서 쓸 수 없음 |
| 이메일을 자동으로 다시 보내지 않음 | 답만 늦은 경우 같은 메일이 두 번 가지 않게 함. 실패하면 코드를 무효로 하고 회원이 다시 요청 |

| 코드 | 하는 일 |
|---|---|
| `backend/accounts/deletion.py` | 본인 확인 기록, 요청, 취소 |
| `backend/accounts/deletion_code.py`, `mailer.py`, `ses.py` | 이메일 코드와 발송. SES 연결과 받는 사람 제한 |
| `backend/accounts/admin_members.py` | 관리자 조회. `DELETION_APPROVED = False` |
| `frontend/src/pages/settings/DeleteAccountPage.tsx`, `pages/DeletionPendingPage.tsx` | 탈퇴와 "탈퇴 중" 화면 |

기준: [security.md](../policies/security.md) 7장, [database.md](../policies/database.md) 7장

## 관리자 로그인과 회원 조회

**되는 것**: 이메일·비밀번호와 OTP 로그인, 회원 검색·상세, 탈퇴 요청 조회, 활동 기록

| 설계 | 이유 |
|---|---|
| 관리자 계정과 OTP를 서버 명령으로만 등록 | 웹에 관리자 가입 화면이 없음 |
| OTP 비밀 키를 암호화하고 관리자 번호를 함께 넣음 | DB가 유출돼도 바로 쓸 수 없고 다른 관리자에게 옮길 수 없음 |
| 관리자 쿠키를 따로 쓰고 `/api/v1/admin`에만 보냄 | 회원 로그인과 섞이지 않음 |
| 응답 직전에 세션과 권한을 DB에서 다시 확인 | 처리 중에 권한이 해제되면 회원 정보를 보내지 않음 |
| 활동 기록을 저장하지 못하면 조회 결과도 보내지 않음 | 기록 없는 조회가 생기지 않음 |
| 콘텐츠를 바꾸기 전에 시작 기록을 먼저 확정하고 같은 `operation_id`로 결과를 남김. 시작과 결과는 한 줄씩이며, PostgreSQL 커밋의 답만 잃으면 DB를 확인해 없는 결과만 씀 | Neo4j와 PostgreSQL을 함께 확정할 수 없어, 바뀐 콘텐츠에 기록이 없는 경우를 막음 |

| 코드 | 하는 일 |
|---|---|
| `backend/accounts/admin_auth.py`, `admin_otp.py`, `admin_setup.py` | 로그인, 세션, OTP |
| `backend/accounts/admin_views.py`, `admin_members.py` | 회원·탈퇴 조회 API |
| `backend/accounts/admin_log.py` | 활동 기록 |
| `backend/accounts/management/commands` | `create_admin`, `reset_admin_otp`, `revoke_admin` |
| `frontend/admin` | 관리자 화면. `session`이 로그인 상태를 맡음 |

- 새 관리자 API는 `admin_auth.AdminView`로 만들고, 조회한 뒤 `save_log()`를 부릅니다.
- 기준: [security.md](../policies/security.md) 2장. 관리자 만들기: [backend/README.md](../../backend/README.md)의 "관리자 로그인"

## 콘텐츠

**되는 것**: 관리자의 동작 등록·수정(교재명·판본·쪽수, 큐잉 문구, 영상과 자막 주소, 영어 스크립트, 공개 여부), 회원의 공개 동작 목록·검색·상세와 영상 재생

| 코드 | 하는 일 |
|---|---|
| `backend/contents/catalog.py`, `admin_catalog.py` | Neo4j 연결, 관리자 등록·수정 |
| `backend/contents/member_catalog.py`, `views.py` | 공개한 동작만 회원에게 제공. `list_public_ids()`는 사용 중이고 회원 공개를 승인한 판본의 공개 동작 ID를 한 번에 조회. 콘텐츠와 챗봇이 같이 쓸 함수이고 아직 연결 전 |
| `backend/contents/management/commands/prepare_content_catalog.py` | 동작 ID 중복을 막는 Neo4j 제약 |
| `frontend/admin/pages/ContentPage.tsx` | 관리자 콘텐츠 화면. 수정할 때는 바뀐 항목만 보냄. 저장됐는지 모르면 실패와 구분해 알리고, 다시 저장할 때 서버의 값을 먼저 확인(읽지 못하면 보내지 않음) |
| `frontend/src/pages/content`, `pages/SearchPage.tsx`, `pages/practice` | 회원 목록, 상세, 검색, 동작 선택 |
| `frontend/src/components/useApparatusMotions.ts`, `usePaging.ts` | 동작 조회, 기구 선택과 거르기, 쪽 나누기. 모양은 `ApparatusTabs`, `MotionCards`가 맡아 따로 바꿀 수 있음 |

```text
관리자 등록 → Neo4j의 Motion 노드에 저장 (기본은 비공개)
          → 공개로 저장 → 회원 목록·검색·상세에 표시
```

- 회원 API가 보내는 것은 동작 ID, 이름, 기구입니다. 상세에서는 영상을 공개로 설정한 동작만 영상 주소, 자막 주소, 영어 스크립트도 보냅니다. 동작과 교재 출처를 모두 공개한 경우 회원 상세에 교재명·판본·쪽수를 제공합니다. 출처 공개 설정이 없으면 기본 비공개입니다.
- 콘텐츠 목록과 연습 화면은 등록된 동작이 있는 기구를 먼저 보여 줍니다. 회원이 고른 기구는 주소의 `apparatus`에 남아 우선합니다.
- 콘텐츠 목록은 전체 동작을 받은 뒤 화면에서 기구별로 거르고 12개씩 나눕니다. 쪽 번호는 주소의 `page`에 남습니다.
- 상세나 연습에 다녀와서 뒤로 가면 보던 위치로 돌아갑니다. 목록을 다 불러온 뒤에 옮기며, 회원과 관리자 화면 모두 `frontend/src/components/KeepScroll.tsx`가 맡습니다. 새로고침한 뒤와 "더 보기"로 늘린 연습 기록에서는 되돌리지 않습니다.
- 없거나 비공개인 동작의 주소를 열면 안내와 콘텐츠 목록 버튼을 보여 줍니다.
- 검색은 동작 이름과 ID만 비교하므로 영어 이름으로 찾아야 합니다. 화면은 공백만 있는 검색을 막고, 검색어를 서버와 같은 200자까지 받습니다.
- `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`가 모두 비어 있으면 로컬에서는 시험용 동작 1개가 나오고, 배포 서버에서는 503입니다. 일부만 있으면 어디서나 503입니다. `.env.example`에는 앞의 두 값이 적혀 있어, 그대로 복사하면 로컬도 503입니다.
- Neo4j 작업의 제한은 연결 5초, 쿼리 5초, 한 요청의 Neo4j 작업 전체 10초입니다. 넘으면 503을 보냅니다. 값은 `catalog.py`에 있습니다. 서버는 스스로 다시 시도하지 않습니다.
- 10초는 HTTP 응답 시간의 상한이 아닙니다. 실패한 뒤의 정리(롤백, 연결 닫기, 각각 최대 1초), 로그인 확인과 활동 기록 같은 PostgreSQL 작업, 처리할 스레드를 기다리는 시간이 더해집니다. 저장 중에 멈추게 한 검증에서는 응답까지 약 13초가 걸렸습니다(그중 3초는 PostgreSQL을 일부러 늦춘 시간).
- 교재 시험 적재와 제약 준비 명령은 연결 5초, 전체 60초입니다. 교재 전체 적재 명령(`ingest_textbook_bulk`)은 임베딩 시간이 길어 전체 60분입니다.
- 콘텐츠를 지우는 API는 없습니다.

## FAQ와 문의

**되는 것**: 관리자의 FAQ 등록·수정, 회원 언어별 FAQ 조회, 회원의 문의 작성과 조회, 관리자의 답변

| 코드 | 하는 일 |
|---|---|
| `backend/contents/faq.py`, `admin_faq.py` | FAQ. PostgreSQL에 저장 |
| `backend/inquiries` | 문의와 답변 |
| `frontend/src/pages/HelpPage.tsx`, `pages/my/InquiriesPage.tsx` | 회원 화면 |
| `frontend/admin/pages/FaqPage.tsx`, `InquiriesPage.tsx`, `InquiryPage.tsx` | 관리자 화면 |

- 회원이 쓰던 문의가 있으면 메뉴 이동, 뒤로 가기, 새로고침, 로그아웃 전에 묻습니다. `frontend/src/components/useLeaveGuard.tsx`를 씁니다. 쓰던 글을 저장하지는 않으므로 로그인이 끝나면 사라집니다.
- 고른 언어의 질문이나 답변이 비어 있으면 영어로 보여 줍니다.
- 관리자의 문의 상세와 탈퇴 요청 상세에서 회원 번호를 누르면 그 회원의 상세로 갑니다.
- 문의 하나에 답변은 한 번만 등록할 수 있습니다. 이미 답변했으면 409입니다.
- FAQ를 지우는 API는 없습니다.
- 관리자의 콘텐츠와 FAQ 화면은 `frontend/admin/pages/useEditor.ts`를 같이 씁니다. 고친 내용이 있거나 저장하는 중이면 나가기 전에 묻고, 저장이 끝나면 확인 창을 닫아 결과를 보여 줍니다. 중복 저장 방지, 저장 결과와 오류 표시, 목록 갱신도 여기서 처리하고, 입력 조건과 오류 문구는 각 화면이 정합니다.

## 챗봇과 교재 검색

**정한 기준**: 비공개 동작은 챗봇에서도 제외합니다. 공통 안내는 사용 중이고 승인받은 교재에 있으면 씁니다. Neo4j를 쓸 수 없으면 챗봇은 503을 보냅니다. 임베딩 모델이 교재와 다르면 키워드 검색만 씁니다. 네 가지 모두 챗봇 코드에는 아직 연결하지 않았습니다([remaining.md](remaining.md)).

로그인과 필수 약관 동의가 필요한 `POST /api/v1/chat`은 회원이 고른 교재를 PostgreSQL(pgvector)에서 찾고 OpenAI API로 대화하듯 답합니다. 출처와 동작 링크는 서버가 붙입니다. 교재 준비와 청킹 비교는 [backend/README.md](../../backend/README.md#회원-ask-ai-검색과-답변)에 있습니다.

| 코드 | 하는 일 |
|---|---|
| `backend/contents/member_chat.py` | 회원용 챗봇 API. 질문 바꾸기, 되묻기, 답변, 출처 |
| `backend/contents/chat_prompts.py` | AI 지시문. 말투, 교재별 규칙, 안전 규칙 |
| `backend/contents/manual_search.py` | 동작 이름 찾기, 벡터와 키워드 검색, 목록, 비슷한 동작 |
| `backend/contents/manual_parser.py`, `backend/contents/manual_chunks.py` | 교재 PDF를 동작별로 나누고 청크 A/B/C를 만듦 |
| `load_manuals`, `compare_chunking` 명령 | 교재를 나눈 결과 확인(저장은 막음), 청킹 전략 비교 |
| `backend/contents/manual_compare.py`, `compare_manuals` 명령 | 새 교재를 승인된 동작 ID, 저장된 교재와 비교. 저장하지 않음 |
| `backend/contents/manual_load.py`, `manual_revision` 명령 | 교재 판본의 등록, 준비, 전환, 복구, 승인 기록. 관리자 화면을 만들 때도 이 함수를 사용 |
| `backend/contents/manual_revisions.py`, `manual_store.py`, `manual_catalog.py` | 판본의 상태, PostgreSQL 저장, Neo4j 저장과 대조 |
| `backend/contents/manual_ids.py`, `manual_reader.py` | 동작 ID 기준표 읽기, 개정판을 이름과 제목으로 읽고 참조·쪽·목차 확인 |
| `frontend/src/features/chatbot` | 챗봇 화면. 화면 문구는 영어·한국어·중국어이고, 답변과 출처는 서버가 보낸 그대로 표시. 근거가 없거나 되물을 때(`code`)는 회원 언어로 안내하고 고를 버튼을 표시. 대화는 저장하지 않고, 로그아웃·로그인 만료·계정 변경 때 사라짐 |
| `frontend/src/services/api/chat.ts` | 질문 전송, 응답 확인. 빈 답변은 오류로 처리하고, 형식이 맞지 않는 출처와 동작 링크는 화면에 보내지 않음 |
| `backend/contents/reformer_search.py` | 개발용 `/api/chat/`. 로컬 교재 파일의 키워드 검색 |
| `backend/contents/extract_reformer_pages.py`, `chunk_*.py` | 교재 PDF를 글로 바꾸고 나누는 명령 |
| `backend/contents/neo4j_ingestion.py`, `neo4j_vector_search.py` | 합성 데이터로 Neo4j 적재와 벡터 검색 확인 |

- 교재 원본과 추출한 파일은 `data/`에만 두고 GitHub에 올리지 않습니다.
- 사용 중인 판본은 PostgreSQL의 `contents_manual_revision`(`status = active`)으로 정합니다. Neo4j에는 판본마다 `ManualRevision` 노드와 챕터가 있고, 챕터와 동작을 잇는 `HAS_MOTION`에 순서와 쪽수가 있습니다. 읽을 때는 `manual_catalog.revision_key()`로 사용 중인 판본의 것만 고릅니다.
- 교재는 [`manual_revision`](../../backend/README.md#교재-판본-저장과-전환)으로만 저장합니다. 판본 확인과 외부 AI 승인을 거치지 않는 `load_manuals --apply`는 막았습니다. 저장하기 전에 [`compare_manuals`](../../backend/README.md#저장하기-전에-바뀐-것-확인)로 바뀐 것을 확인할 수 있습니다. 이름을 찾지 못한 동작에는 번호를 매기지 않고 사람에게 알립니다.
- 나누는 방식의 비교 결과: [chunking-abc.md](../rag/chunking-abc.md), 이전 실험 [chunking.md](../rag/chunking.md). 실행 방법: [backend/README.md](../../backend/README.md)

## 화면 공통

| 설계 | 이유 | 코드 |
|---|---|---|
| 로그인 상태에 따른 이동을 한곳에서 처리 | 화면마다 확인하지 않아 빠뜨리지 않음. 실제 권한은 서버가 확인 | `frontend/src/session` |
| API 호출을 `request()` 하나로 처리 | CSRF 토큰과 오류 형식이 모든 화면에서 같음 | `frontend/src/services/api/client.ts` |
| 마이페이지와 연습 기록은 동작 목록을 1분 동안 함께 사용 | 두 화면을 오갈 때 같은 API를 다시 부르지 않음. 실패한 응답은 남기지 않음 | `frontend/src/pages/my/useMotions.ts` |
| 로그아웃 버튼의 처리 중 상태와 오류를 한곳에서 처리 | 상단 메뉴, 설정, 관리자 화면의 동작이 같음 | `frontend/src/components/useSignOut.ts` |
| 가입 약관과 녹음 동의의 저장 상태와 오류를 한곳에서 처리 | 문서 버전이 바뀌면 두 화면 모두 처음부터 다시 받고, 겹쳐 눌러도 한 번만 저장 | `frontend/src/components/useConsentSubmit.ts` |
| 가짜 서버(Mock)는 개발에서만 사용 | 백엔드 없이 화면을 만들 수 있음. 빌드한 결과는 항상 실제 서버를 부름 | `frontend/src/mocks`, `frontend/admin/mocks` |
| 회원 화면은 영어·한국어·중국어 | 문구가 하나라도 빠지면 빌드가 실패 | `frontend/src/i18n` |

관리자 운영 현황은 `GET /api/v1/admin/overview`의 PostgreSQL 집계를 표시합니다. 활성 회원과 미답변 문의는 현재 건수이며, 신규 가입과 연습 제출은 시드니 기준 오늘의 건수입니다. AI/API 사용량과 비용은 계측 준비 중입니다. 회원과 문의 목록 API에는 활성 회원이나 미답변만 고르는 조건이 없어 카드에서 전체 목록으로 연결합니다.

"준비 중"으로 나오는 것은 회원 웹의 영상입니다. 화면 주소는 `frontend/src/app/router.tsx`, `frontend/admin/router.tsx`에 있습니다.
