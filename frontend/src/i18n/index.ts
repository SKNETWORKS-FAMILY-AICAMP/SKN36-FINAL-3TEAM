import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import ko from './locales/ko.json'
import zh from './locales/zh.json'

export const languages = [
  { code: 'en', name: 'English' },
  { code: 'ko', name: '한국어' },
  { code: 'zh', name: '中文' },
] as const

export type Language = (typeof languages)[number]['code']

// TODO(PENDING): 한국어·중국어 번역 검수를 받으면 locales의 문구 수정
// ko.json이나 zh.json에 빠진 문구가 있으면 빌드가 실패합니다.
const resources: Record<Language, { translation: typeof en }> = {
  en: { translation: en },
  ko: { translation: ko },
  zh: { translation: zh },
}

const STORAGE_KEY = 'language'
const htmlLang: Record<Language, string> = { en: 'en', ko: 'ko', zh: 'zh-CN' }

function isLanguage(value: string | null): value is Language {
  return languages.some(({ code }) => code === value)
}

// 브라우저 설정에 따라 저장소 접근이 막힐 수 있습니다. 그때는 영어로 시작합니다.
function readSavedLanguage(): Language {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    return isLanguage(saved) ? saved : 'en'
  } catch {
    return 'en'
  }
}

export async function changeLanguage(language: Language) {
  await i18n.changeLanguage(language)
  document.documentElement.lang = htmlLang[language]
  try {
    localStorage.setItem(STORAGE_KEY, language)
  } catch {
    // 저장하지 못해도 지금 화면의 언어는 바뀝니다.
  }
}

const initialLanguage = readSavedLanguage()
document.documentElement.lang = htmlLang[initialLanguage]

void i18n.use(initReactI18next).init({
  resources,
  lng: initialLanguage,
  fallbackLng: 'en',
  interpolation: { escapeValue: false }, // React가 이미 처리합니다.
})

export default i18n
