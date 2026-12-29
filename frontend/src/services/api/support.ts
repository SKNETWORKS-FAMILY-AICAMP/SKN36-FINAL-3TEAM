import type { Language } from '../../i18n'
import type { FaqItem, Inquiry, InquiryList } from '../../types/support'
import { request } from './client'

export function getFaqs(language: Language) {
  return request<{ items: FaqItem[] }>('GET', `/faqs?${new URLSearchParams({ language })}`)
}

export function getInquiries(page: number) {
  return request<InquiryList>('GET', `/me/inquiries?page=${page}`)
}

export function sendInquiry(body: string) {
  return request<Inquiry>('POST', '/me/inquiries', { body })
}
