import 'i18next'
import type en from './locales/en.json'

// 없는 문구 이름을 쓰면 빌드할 때 알려 줍니다.
declare module 'i18next' {
  interface CustomTypeOptions {
    resources: { translation: typeof en }
  }
}
