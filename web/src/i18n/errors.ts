// @contributor QiHao
import { locale } from '../composables/usePreferences'
import { t } from './messages'

const errors: Record<string, string> = {
  MAIL_DISABLED: 'Email delivery is disabled. Please contact the administrator.',
  MAIL_DELIVERY_FAILED: 'Unable to send the code. Try again later.',
  EMAIL_VERIFICATION_FAILED: 'The code is incorrect or has expired.',
  EMAIL_BINDING_CONFLICT: 'Check your linked email or try a different address.',
  EMAIL_RATE_LIMITED: 'Too many requests. Please wait before requesting another code.',
  RECOVERY_FAILED: 'Unable to reset the password. Check the username and all three answers, or try again later.',
  INVALID_CURRENT_PASSWORD: 'The current password is incorrect.',
  INVALID_CREDENTIALS: 'Incorrect username or password.',
  AUTH_REQUIRED: 'Please sign in to continue.',
  ORIGIN_NOT_ALLOWED: 'This site is not allowed to send this request.',
  JOB_NOT_FOUND: 'This translation is unavailable.',
  UPLOAD_NOT_FOUND: 'This upload has expired or is unavailable. Check the file again.',
  CHAPTER_NOT_FOUND: 'This chapter is unavailable.',
  USERNAME_TAKEN: 'This username is already taken.',
  INVALID_USERNAME: 'Start with an English letter. Use 1–64 ASCII letters, digits or symbols, without spaces.',
  INVALID_PASSWORD: 'Include an uppercase letter, a lowercase letter and a number.',
  JOB_NOT_READY: 'This translation is not ready yet.',
  JOB_NOT_RETRYABLE: 'This translation cannot be retried.',
  FILE_TOO_LARGE: 'This file is too large. Choose a smaller file.',
  UNSUPPORTED_FILE_FORMAT: 'Choose a TXT, EPUB or PDF file.',
  TXT_INVALID_ENCODING: 'Save the text file as UTF-8 and choose it again.',
  EMPTY_BOOK: 'The book has no readable text. Choose a file with text.',
  PDF_NO_TEXT_LAYER: 'Choose a PDF with selectable text.',
  PDF_PASSWORD_REQUIRED: 'Choose a PDF that opens without a password.',
  INVALID_SOURCE_FILE: 'The file is damaged or incomplete. Export it again.',
  FILE_CHECK_TIMEOUT: 'The file check exceeded its limits. Try again or choose a smaller file.',
  INVALID_REQUEST: 'The request is invalid. Check your input and try again.',
  UNSUPPORTED_LANGUAGE_PAIR: 'Only English to Chinese is supported.',
  ARTIFACT_UNAVAILABLE: 'This download is temporarily unavailable. Try again later.',
  TRANSLATION_TIMEOUT: 'Translation timed out.',
  TRANSLATION_AUTH_FAILED: 'Ask the administrator to check the translation service credentials, then retry.',
  TRANSLATION_QUOTA_EXCEEDED: 'The translation quota is exhausted. Retry when more quota is available.',
  FIXTURE_TRANSLATION_MISSING: 'Ask the administrator to update the offline dictionary or switch translation modes, then retry.',
  TRANSLATION_RATE_LIMITED: 'The translation service is rate-limited. Try again later.',
  TRANSLATION_UNAVAILABLE: 'The translation service is unavailable.',
  EXPORT_FAILED: 'The bilingual book could not be exported.',
  WORKER_INTERRUPTED: 'Processing was interrupted. Retry this translation.',
}

export function serviceMessage(code: string, message: string) {
  if (locale.value === 'zh-CN' && message) return message
  return (locale.value === 'en' && errors[code]) || t('请求未完成，请稍后重试。')
}
