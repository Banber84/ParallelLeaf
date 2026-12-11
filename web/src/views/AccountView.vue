<!-- @contributor QiHao -->
<script setup lang="ts">
import { onScopeDispose, ref } from 'vue'
import { useRouter } from 'vue-router'
import { auth, recoveryQuestions, type RecoveryAnswers } from '../api/auth'
import { errorText } from '../api/client'
import { useSession } from '../composables/useSession'
import { t } from '../i18n/messages'

const { user, clear } = useSession()
const router = useRouter()
const nickname = ref(user.value?.nickname ?? '')
const bio = ref(user.value?.bio ?? '')
const answers = ref<RecoveryAnswers>(['', '', ''])
const password = ref('')
const confirmation = ref('')
const currentPassword = ref('')
const saved = ref(false)
type Action = 'profile' | 'password' | 'delete'
const busy = ref(false)
const errors = ref<Record<Action, string>>({ profile: '', password: '', delete: '' })
const controller = new AbortController()
onScopeDispose(() => controller.abort())

async function submit(action: Action) {
  if (busy.value || !user.value) return
  errors.value[action] = ''
  if (action === 'password') {
    if (answers.value.some(answer => !answer.trim())) errors.value.password = t('请填写全部三个答案。')
    else if (password.value !== confirmation.value) errors.value.password = t('两次输入的密码不一致。')
    if (errors.value.password) return
  }
  busy.value = true
  const signal = controller.signal
  try {
    if (action === 'profile') {
      saved.value = false
      const account = await auth.updateProfile(nickname.value, bio.value, signal)
      if (signal.aborted) return
      user.value = account
      nickname.value = account.nickname
      bio.value = account.bio
      saved.value = true
    } else {
      const username = user.value.username
      if (action === 'password') await auth.changePassword(answers.value, password.value, signal)
      else await auth.deleteAccount(currentPassword.value, signal)
      if (signal.aborted) return
      clear()
      await router.replace({ name: 'login', state: action === 'password' ? { resetUsername: username } : { accountDeleted: true } })
    }
  } catch (error) {
    if (!signal.aborted) errors.value[action] = errorText(error)
  } finally { busy.value = false }
}
</script>

<template>
  <div class="account-page settings-body">
    <header class="page-heading"><h1>{{ t('账号管理') }}</h1></header>
    <section class="panel" aria-labelledby="profile-heading">
      <h2 id="profile-heading">{{ t('个人资料') }}</h2>
      <p class="meta">{{ t('用户名') }} · <bdi>{{ user?.username }}</bdi></p>
      <form @submit.prevent="submit('profile')" @input="saved = false">
        <label for="nickname">{{ t('昵称') }}</label>
        <input id="nickname" v-model="nickname" maxlength="64" autocomplete="nickname" />
        <label for="bio">{{ t('个人简介') }}</label>
        <textarea id="bio" v-model="bio" maxlength="300" rows="3"></textarea>
        <p v-if="errors.profile" role="alert" class="error">{{ errors.profile }}</p>
        <button class="primary" :disabled="busy">{{ t('保存资料') }}</button>
        <p v-if="saved" role="status">{{ t('个人资料已保存。') }}</p>
      </form>
    </section>
    <details class="panel">
      <summary>{{ t('修改密码') }}</summary>
      <form @submit.prevent="submit('password')">
        <p class="meta">{{ t('请按注册时的大小写回答三个问题。修改成功后，所有设备均需重新登录。') }}</p>
        <template v-for="(question, index) in recoveryQuestions" :key="question">
          <label :for="'answer-' + index">{{ t(question) }}</label>
          <input :id="'answer-' + index" v-model="answers[index]" type="password" required maxlength="128" autocomplete="off" />
        </template>
        <label for="new-password">{{ t('新密码') }}</label>
        <input id="new-password" v-model="password" type="password" required autocomplete="new-password" aria-describedby="password-rule" />
        <small id="password-rule">{{ t('须包含大写字母、小写字母和数字。') }}</small>
        <label for="confirm-password">{{ t('确认密码') }}</label>
        <input id="confirm-password" v-model="confirmation" type="password" required autocomplete="new-password" />
        <p v-if="errors.password" role="alert" class="error">{{ errors.password }}</p>
        <button class="primary" :disabled="busy">{{ t('修改密码') }}</button>
      </form>
    </details>
    <details class="panel deletion">
      <summary>{{ t('注销账号') }}</summary>
      <form @submit.prevent="submit('delete')">
        <p id="delete-info" class="meta">{{ t('注销会永久删除你的个人资料、翻译任务、原书和成品，所有设备都会退出登录。') }}</p>
        <label for="current-password">{{ t('当前密码') }}</label>
        <input id="current-password" v-model="currentPassword" type="password" required autocomplete="current-password" />
        <p v-if="errors.delete" role="alert" class="error">{{ errors.delete }}</p>
        <button :disabled="busy" aria-describedby="delete-info">{{ t('永久注销账号') }}</button>
      </form>
    </details>
  </div>
</template>

<style scoped>
.panel + .panel { margin-top: 1rem; }
summary { cursor: pointer; font: 600 1.35rem/1.3 var(--serif); }
form { display: grid; gap: .4rem; margin-top: 1rem; }
label { margin-top: .5rem; font-weight: 600; }
input, textarea { width: 100%; color: var(--ink); background: var(--surface); border: 1px solid var(--control-line); border-radius: 5px; padding: .55rem .7rem; font: inherit; }
textarea { resize: vertical; }
button { justify-self: start; margin-top: .7rem; }
.deletion button, .deletion summary { color: var(--error); }
.deletion button { border-color: var(--error); }
.meta { margin-top: .4rem; overflow-wrap: anywhere; }
</style>
