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
| `src/mocks/server.ts` | 가짜 약관 문구 정리 | 승인된 문구를 서버가 보내면 |
| `src/components/motionPicture.ts` | 동작 그림(`src/assets/mat.svg`, `studio.svg`)을 동작 사진으로 교체 | 사용이 허락된 사진을 받으면 |
| `src/mocks/practice.ts` | 예시 동작과 연습 기록 정리 | 콘텐츠·기록 API가 만들어지면 |

## TODO(INTEGRATION) 실제 API와 백엔드 연동

| 위치 | 고칠 것 | 언제 |
|---|---|---|
| `src/services/api/client.ts` | Mock을 끄고 실제 서버로 로그인·권한 확인 | 회원 API가 만들어지면 |
| `src/services/api/auth.ts` | Google 로그인 주소와 필드 맞추기 | Google 로그인 서버가 만들어지면 |
| `src/components/LanguageSelect.tsx` | 고른 언어를 서버에도 저장 | `PATCH /me/settings`가 만들어지면 |
| `src/pages/DeletionPendingPage.tsx` | 삭제 예정 날짜와 탈퇴 취소 추가 | 탈퇴 API가 만들어지면 |
| `src/pages/SearchPage.tsx` | 검색 결과 표시 | 검색 API가 만들어지면 |
| `src/app/router.tsx` | 분석 중에 메뉴 숨김 | 분석 상태 API가 만들어지면 |
| `src/pages/record/RecordPage.tsx` | 녹음·검토 기능 연결 | 녹음·검토 기능이 만들어지면 |
| `src/pages/record/LevelSelect.tsx` | 난이도에 맞는 예시 문장과 키워드 표시 | 콘텐츠 API가 만들어지면 |

## TODO(PENDING) 협의나 기관 승인 필요

| 위치 | 고칠 것 | 언제 |
|---|---|---|
| `src/services/api/auth.ts` | 동의 여러 개를 한 번에 보내는 형식 | `POST /consents` 형식이 확정되면 |
| `src/mocks/server.ts` | 위 형식에 맞춰 Mock 수정 | `POST /consents` 형식이 확정되면 |
| `src/i18n/index.ts` | 한국어·중국어 문구 | 번역 검수를 받으면 |
| `src/app/MemberLayout.tsx` | 챗봇 디자인, 번역, 로그인 만료 처리 | 챗봇 담당과 협의하면 |
| `src/services/api/content.ts` | 동작 목록 주소 | 콘텐츠 목록 API가 확정되면 |
| `src/types/content.ts` | 동작 정보 형식 | 콘텐츠 API가 확정되면 |
| `src/pages/record/RecordPage.tsx` | 난이도 전달 방식 | 전달 방식이 확정되면 |
| `src/pages/record/LevelSelect.tsx` | 추천 난이도 표시 | 추천 기준이 확정되면 |
| `src/pages/record/RecordingConsent.tsx` | 녹음·외부 AI 동의 요약 문구 | 동의 문구가 승인되면 |
| `src/pages/my/ActivityGrid.tsx` | 연습한 날의 시작일과 주 경계 | 기준이 확정되면 |
| `src/pages/my/ResumeCard.tsx` | 이어서 할 동작이 없어졌을 때 처리 | 처리 방법이 확정되면 |

## TODO(LATER) 추후 개발

| 위치 | 고칠 것 | 언제 |
|---|---|---|
| `src/pages/login/LoginPage.tsx` | WeChat, WhatsApp, LINE 버튼 추가 | 해당 연동을 시작하면 |
