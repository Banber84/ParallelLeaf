// @contributor QiHao
import { jsonPost, request } from './client'

export type RecoveryAnswers = [string, string, string]

interface AccountResponse { user_id: string; username: string }

async function account(response: Response) {
  const data: AccountResponse = await response.json()
  return { userId: data.user_id, username: data.username }
}

export const auth = {
  async me() { return account(await request('/auth/me')) },
  async login(username: string, password: string, signal: AbortSignal) {
    return account(await request('/auth/login', jsonPost({ username, password }, signal)))
  },
  async register(username: string, password: string, answers: RecoveryAnswers, signal: AbortSignal) {
    await request('/auth/register', jsonPost({ username, password, answers }, signal))
  },
  async resetPassword(username: string, answers: RecoveryAnswers, newPassword: string, signal: AbortSignal) {
    await request('/auth/reset-password', jsonPost({ username, answers, new_password: newPassword }, signal))
  },
  async logout() { await request('/auth/logout', { method: 'POST' }) },
}
