<!-- @contributor QiHao -->
<script setup lang="ts">
import { onMounted, onScopeDispose, ref } from 'vue'
import { useRouter } from 'vue-router'
import { auth, recoveryQuestions, type RecoveryAnswers } from '../api/auth'
import { errorText } from '../api/client'
import { useSession } from '../composables/useSession'
import { t } from '../i18n/messages'
import EmailForm from '../components/EmailForm.vue'

const { user, clear } = useSession()
const router = useRouter()
const nickname = ref(user.value?.nickname ?? '')
const bio = ref(user.value?.bio ?? '')
const answers = ref<RecoveryAnswers>(['', '', ''])
const password = ref('')
const confirmation = ref('')
const currentPassword = ref('')
const saved = ref(false)
const emailStatus = ref<Awaited<ReturnType<typeof auth.emailStatus>>>()
const statusError = ref('')
const emailSaved = ref(false)
const emailPanel = ref<HTMLDetailsElement>()
type Action = 'profile' | 'password' | 'delete'
const busy = ref(false)
const errors = ref<Record<Action, string>>({ profile: '', password: '', delete: '' })
const controller = new AbortController()
onScopeDispose(() => controller.abort())

async function loadEmail() {
  const { signal } = controller
  statusError.value = ''
  emailStatus.value = undefined
  try {
    const status = await auth.emailStatus(signal)
    if (!signal.aborted) emailStatus.value = status
  } catch (error) {
    if (!signal.aborted) statusError.value = errorText(error)
  }
}
onMounted(loadEmail)

function bindingUpdated() {
  emailSaved.value = true
  if (emailPanel.value) emailPanel.value.open = false
  answers.value = ['', '', '']
  password.value = confirmation.value = errors.value.password = ''
  void loadEmail()
}

async function passwordUpdated() {
  const username = user.value?.username
  clear()
  await router.replace({ name: 'login', state: { resetUsername: username } })
}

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
      if (action === 'password') await auth.changePassword(answers.value, password.value, signal)
      else await auth.deleteAccount(currentPassword.value, signal)
      if (signal.aborted) return
      if (action === 'password') return await passwordUpdated()
      clear()
      await router.replace({ name: 'login', state: { accountDeleted: true } })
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
    <section v-if="!emailStatus" class="panel">
      <h2>{{ t('邮箱') }}</h2>
      <template v-if="statusError">
        <p role="alert" class="error">{{ statusError }}</p>
        <button type="button" @click="loadEmail">{{ t('重试') }}</button>
      </template>
      <p v-else role="status" class="meta">{{ t('正在读取邮箱状态…') }}</p>
    </section>
    <details v-else ref="emailPanel" class="panel" @toggle="emailSaved = false">
      <summary>{{ emailStatus.maskedEmail ? t('更改邮箱') : t('绑定邮箱') }}
        <bdi class="address">{{ emailStatus.maskedEmail || t('未绑定') }}</bdi>
      </summary>
      <p v-if="!emailStatus.enabled" role="status" class="meta">{{ t('邮件服务未启用，请联系管理员。') }}</p>
      <template v-else>
        <p class="meta">{{ emailStatus.maskedEmail ? t('输入当前密码，分别验证原邮箱和新邮箱。') : t('绑定后，请使用邮箱验证码修改或找回密码。') }}</p>
        <EmailForm v-model:busy="busy" :action="emailStatus.maskedEmail ? 'change' : 'bind'" @verified="bindingUpdated" />
      </template>
    </details>
    <p v-if="emailSaved" role="status" class="notice">{{ t('邮箱已更新。') }}</p>
    <details v-if="emailStatus" class="panel">
      <summary>{{ t('修改密码') }}</summary>
      <template v-if="emailStatus.maskedEmail">
        <p v-if="!emailStatus.enabled" class="meta">{{ t('邮件服务未启用，请联系管理员。') }}</p>
        <template v-else>
          <p class="meta">{{ t('请验证已绑定的邮箱 {email}。修改成功后，所有设备均需重新登录。', { email: emailStatus.maskedEmail }) }}</p>
          <EmailForm v-model:busy="busy" action="reset" :masked-email="emailStatus.maskedEmail" @verified="passwordUpdated" />
        </template>
      </template>
      <form v-else @submit.prevent="submit('password')">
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
.address { margin-inline-start: .5rem; font: 400 .92rem/1.5 system-ui, sans-serif; color: var(--muted); overflow-wrap: anywhere; }
form { display: grid; gap: .4rem; margin-top: 1rem; }
label { margin-top: .5rem; font-weight: 600; }
input, textarea { width: 100%; color: var(--ink); background: var(--surface); border: 1px solid var(--control-line); border-radius: 5px; padding: .55rem .7rem; font: inherit; }
textarea { resize: vertical; }
button { justify-self: start; margin-top: .7rem; }
.deletion button, .deletion summary { color: var(--error); }
.deletion button { border-color: var(--error); }
.meta { margin-top: .4rem; overflow-wrap: anywhere; }
</style>
