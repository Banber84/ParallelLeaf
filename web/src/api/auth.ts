// @contributor QiHao
import { jsonPost, request } from './client'

export const recoveryQuestions = ['你最喜欢的一本书叫什么？', '你想去哪个虚构的地方？', '你最喜欢的故事角色叫什么？'] as const
export type RecoveryAnswers = [string, string, string]

interface AccountResponse { user_id: string; username: string; nickname: string; bio: string }

async function account(response: Response) {
  const data: AccountResponse = await response.json()
  return { userId: data.user_id, username: data.username, nickname: data.nickname, bio: data.bio }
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
  async updateProfile(nickname: string, bio: string, signal: AbortSignal) {
    return account(await request('/auth/me/profile', { ...jsonPost({ nickname, bio }, signal), method: 'PUT' }))
  },
  async changePassword(answers: RecoveryAnswers, newPassword: string, signal: AbortSignal) {
    await request('/auth/me/password', jsonPost({ answers, new_password: newPassword }, signal))
  },
  async deleteAccount(password: string, signal: AbortSignal) {
    await request('/auth/me', { ...jsonPost({ password }, signal), method: 'DELETE' })
  },
  async logout() { await request('/auth/logout', { method: 'POST' }) },
}
