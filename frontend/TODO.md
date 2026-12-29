# 프론트엔드 임시 항목

코드의 `TODO(...)` 주석과 같은 목록입니다. 고치면 주석과 이 표의 줄을 함께 지웁니다.

코드에서 찾기: `git grep -n "TODO("`

## TODO(TEMP) 임시 디자인, 이미지, 문구, 데이터

| 위치 | 고칠 것 | 언제 |
|---|---|---|
| `src/app/AuthLayout.tsx` | 시작·로그인 그림(`src/assets/studio.svg`)을 실제 기구 사진으로 교체 | 사용이 허락된 사진을 받으면 |
| `src/components/Brand.tsx` | 글자와 탭 아이콘(`public/favicon.svg`)을 로고로 교체 | 로고가 확정되면 |
| `src/styles/tokens.css` | 상태 색상(성공, 주의, 오류) 교체 | 색상이 확정되면 |
| `src/styles/tokens.css` | RingRing 캐릭터 색 교체 | 캐릭터 색이 확정되면 |
| `src/styles/tokens.css` | 글꼴 교체 | 글꼴이 확정되면 |
| `src/pages/PreparingPage.tsx` | "준비 중" 화면 삭제 | 모든 화면을 만들면 |
| `src/components/LoadError.tsx` | 없는 API일 때 보여 주는 "준비 중"(`preparing`) 삭제. 남은 곳은 `src/pages/record/RecordPage.tsx` | 콘텐츠 API는 연결됨. 콘텐츠 담당과 확인한 뒤 |
| `src/services/api/content.ts` | 테스트 동작(`testMotions`)과 `VITE_USE_TEST_MOTION` 삭제 | 콘텐츠 API는 연결됨. 콘텐츠 담당과 확인한 뒤 |
| `src/mocks/server.ts` | 가짜 약관 문구 정리 | 승인된 문구를 서버가 보내면 |
| `src/components/motionPicture.ts` | 동작 그림(`src/assets/mat.svg`, `studio.svg`)을 동작 사진으로 교체 | 사용이 허락된 사진을 받으면 |
| `admin/mocks/server.ts` | 개발용 관리자 계정과 OTP 삭제 | 개발 기본 설정을 실제 서버로 바꾸면 |
| `admin/router.tsx` | 개발용 화면 `/dev` 삭제 | 실제 관리자 로그인으로 모든 화면을 확인할 수 있으면 |
| `admin/mocks/state.ts` | 예시 회원과 탈퇴 요청 정리 | 개발 기본 설정을 실제 서버로 바꾸면 |
| `src/mocks/state.ts` | 계정별 언어, 동의, 탈퇴 상태의 브라우저 저장 삭제 | 개발 기본 설정을 실제 서버로 바꾸면 |
| `src/mocks/deletion.ts` | 개발용 비밀번호와 이메일 코드 삭제 | 개발 기본 설정을 실제 서버로 바꾸면 |
| `src/app/router.tsx` | 개발용 화면 `/dev`, `/dev/google` 삭제 | 실제 로그인으로 모든 화면을 확인할 수 있으면 |
| `src/pages/dev/AttemptPanel.tsx` | 녹음 제출과 결과 확인 화면 삭제 | 녹음 화면과 피드백 화면이 API에 연결되면 |
| `src/mocks/practice.ts` | 예시 동작과 연습 기록 정리 | 개발 기본 설정을 실제 서버로 바꾸면 |

## TODO(INTEGRATION) 실제 API와 백엔드 연동

| 위치 | 고칠 것 | 언제 |
|---|---|---|
| `src/services/api/client.ts` | 개발 기본 설정을 Mock에서 실제 서버로 바꾸기 | 실제 Google 로그인을 확인하면. 콘텐츠 API는 있음 |
| `src/services/api/auth.ts` | 실제 Google 계정으로 로그인과 가입 확인 | Google 클라이언트를 받으면 |
| `src/services/api/account.ts` | Google 회원의 탈퇴 코드를 실제 이메일로 확인 | AWS에 이메일 스택을 만들면 |
| `src/services/api/chat.ts` | 근거 없음(`NO_EVIDENCE`) 안내를 실제 응답으로 확인. 그 전에는 서버의 영어 안내가 나옴 | 서버가 `NO_EVIDENCE`를 보내면 |
| `src/app/router.tsx` | 분석 중에 메뉴 숨김 | 분석 상태 API가 확정되고 피드백 화면을 만들면. 지금 API는 개발용 |
| `src/pages/my/feedback.ts` | 연습 기록에서 피드백 화면으로 연결. 값을 `true`로 바꾸면 링크와 안내 문구가 돌아옴 | 피드백 화면을 만들면 |
| `src/pages/record/RecordPage.tsx` | 녹음·검토 기능 연결. 최대 길이는 `src/types/practice.ts`의 `MAX_RECORDING_SECONDS` 사용 | 녹음·검토 기능이 만들어지면 |
| `src/pages/record/LevelSelect.tsx` | 난이도에 맞는 예시 문장과 키워드 표시 | 회원용 콘텐츠 API가 큐잉 문장을 보내면. 지금은 보내지 않음 |

## TODO(PENDING) 협의나 기관 승인 필요

| 위치 | 고칠 것 | 언제 |
|---|---|---|
| `src/services/api/auth.ts` | 동의 여러 개를 한 번에 보내는 형식 | `POST /consents` 형식이 확정되면 |
| `src/mocks/server.ts` | 위 형식에 맞춰 Mock 수정 | `POST /consents` 형식이 확정되면 |
| `src/services/api/auth.ts` | 가입을 그만둘 때 가입 대기를 지우는 주소 | Google 가입 API가 확정되면 |
| `src/mocks/server.ts` | 위 주소에 맞춰 Mock 수정 | Google 가입 API가 확정되면 |
| `src/i18n/index.ts` | 한국어·중국어 문구 | 번역 검수를 받으면 |
| `src/services/api/practice.ts` | 녹음 제출, 결과 조회, 다시 분석의 주소와 형식 | `api.md` 5장이 확정되면 |
| `src/mocks/practice.ts` | 녹음 제출, 결과 조회, 다시 분석 Mock | `api.md` 5장이 확정되면 |
| `src/types/content.ts` | 동작 정보 형식 | 콘텐츠 API가 확정되면 |
| `src/pages/record/RecordPage.tsx` | 난이도 전달 방식 | 전달 방식이 확정되면 |
| `src/pages/record/LevelSelect.tsx` | 추천 난이도 표시 | 추천 기준이 확정되면 |
| `src/pages/record/RecordingConsent.tsx` | 녹음·외부 AI 동의 요약 문구 | 동의 문구가 승인되면 |
| `src/pages/settings/SettingsPage.tsx` | 이메일 표시 | 회원 상태 응답에 이메일을 넣기로 정해지면 |
| `src/pages/settings/RecordingConsentCard.tsx` | 철회한 뒤 저장된 녹음·전사문·점수의 처리 안내. 지금은 철회한 동안 서버가 재생을 막지만(임시 기준) 화면에는 안내가 없음 | 처리 방법이 승인되면 |
| `src/pages/settings/DeleteAccountPage.tsx` | 삭제 항목과 안내 문구 | 삭제·보관 기준이 승인되면 |
| `vite.admin.config.ts` | 관리자 웹 폴더와 배포 주소 | 팀에서 위치와 주소를 정하면 |
| `admin/mocks/server.ts` | OTP 실패 횟수와 잠금 시간(지금은 5번, 5분). 5분 대기와 20번 잠금은 서버에만 있음 | 제한 기준이 확정되면 |
| `admin/pages/DeletionPage.tsx` | 실제 서버에서도 삭제 처리 허용. 서버(`backend/accounts/admin_views.py`)와 함께 바꾸기 | 삭제·보관 기준이 승인되면 |
| `src/pages/my/ActivityGrid.tsx` | 연습한 날의 시작일과 주 경계 | 기준이 확정되면 |
| `src/pages/my/ResumeCard.tsx` | 이어서 할 동작이 없어졌을 때 처리 | 처리 방법이 확정되면 |

## TODO(LATER) 추후 개발

| 위치 | 고칠 것 | 언제 |
|---|---|---|
| `src/pages/login/LoginPage.tsx` | WeChat, WhatsApp, LINE 버튼 추가 | 해당 연동을 시작하면 |
| `src/app/TopBar.tsx` | 뒤로 가기 동작 통일 | 디자인 최종 검수 때 |
| `src/components/SearchForm.tsx` | 공백만 있는 검색 막기 | 디자인 최종 검수 때 |
