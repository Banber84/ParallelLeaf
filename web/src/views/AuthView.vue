<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { computed, nextTick, onScopeDispose, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, ArrowUpRight, Eye, EyeOff, LockKeyhole, Settings, UserRound } from '@lucide/vue'
import BrandMark from '../components/BrandMark.vue'
import BookSample from '../components/BookSample.vue'
import { auth, recoveryQuestions, type RecoveryAnswers } from '../api/auth'
import { ApiError, errorText } from '../api/client'
import { useSession } from '../composables/useSession'
import { returnTarget } from '../router'

const route = useRoute()
const router = useRouter()
const registering = computed(() => route.name === 'register')
const recovering = computed(() => route.name === 'recover')
const settingPassword = computed(() => registering.value || recovering.value)
const heading = computed(() => recovering.value ? t('找回密码') : registering.value ? t('创建账号') : t('登录书房'))
const action = computed(() => recovering.value ? t('重置密码') : registering.value ? t('注册账号') : t('登录'))
const answers = ref<RecoveryAnswers>(['', '', ''])
const missingAnswer = computed(() => answers.value.findIndex(answer => !answer.trim()))
const answerInputs = ref<HTMLInputElement[]>([])
const { user } = useSession()
const registeredUsername: string = window.history.state?.registeredUsername || ''
const deleted = window.history.state?.accountDeleted === true
const resetUsername: string = window.history.state?.resetUsername || ''
const username = ref(registeredUsername || resetUsername)
const password = ref('')
const confirmation = ref('')
const checkConfirmation = ref(false)
const confirmationError = computed(() => {
  if (!settingPassword.value || !checkConfirmation.value) return ''
  if (!confirmation.value) return t('请再次输入密码。')
  return confirmation.value === password.value ? '' : t('两次输入的密码不一致。')
})
const nameInput = ref<HTMLInputElement>()
const passwordInput = ref<HTMLInputElement>()
const confirmationInput = ref<HTMLInputElement>()
const nameError = ref('')
const passwordError = ref('')
const formError = ref('')
const busy = ref(false)
const visible = ref(false)
const controller = new AbortController()
onScopeDispose(() => controller.abort())

async function focusError() {
  await nextTick()
  if (nameError.value) nameInput.value?.focus()
  else if (settingPassword.value && missingAnswer.value >= 0) answerInputs.value[missingAnswer.value]?.focus()
  else if (passwordError.value) passwordInput.value?.focus()
  else if (confirmationError.value) confirmationInput.value?.focus()
}
async function submit() {
  if (busy.value) return
  nameError.value = username.value ? '' : t('请输入用户名。')
  passwordError.value = password.value ? '' : t('请输入密码。')
  formError.value = ''
  if (settingPassword.value) {
    checkConfirmation.value = true
    if (registering.value && !/^[A-Za-z][!-~]{0,63}$/.test(username.value)) {
      nameError.value = t('用户名须以英文字母开头，长度为 1–64 个字符，可使用英文字母、数字和半角符号，不能包含空格。')
    }
    if (!/[A-Z]/.test(password.value) || !/[a-z]/.test(password.value) || !/[0-9]/.test(password.value)) {
      passwordError.value = t('密码需同时包含大写字母、小写字母和数字。')
    }
  }
  if (nameError.value || passwordError.value || confirmationError.value || (settingPassword.value && missingAnswer.value >= 0)) { await focusError(); return }
  busy.value = true
  try {
    if (settingPassword.value) {
      if (recovering.value) await auth.resetPassword(username.value, answers.value, password.value, controller.signal)
      else await auth.register(username.value, password.value, answers.value, controller.signal)
      if (!controller.signal.aborted) await router.replace({
        name: 'login', query: route.query, state: recovering.value ? { resetUsername: username.value } : { registeredUsername: username.value },
      })
    } else {
      const account = await auth.login(username.value, password.value, controller.signal)
      if (controller.signal.aborted) return
      user.value = account
      await router.replace(returnTarget(route.query.next))
    }
  } catch (error) {
    if (controller.signal.aborted) return
    if (error instanceof ApiError && ['INVALID_USERNAME', 'USERNAME_TAKEN'].includes(error.code)) nameError.value = errorText(error)
    else if (error instanceof ApiError && error.code === 'INVALID_PASSWORD') passwordError.value = errorText(error)
    else formError.value = errorText(error)
    await focusError()
  } finally { busy.value = false }
}
</script>

<template>
  <div class="auth-page" :class="{ 'login-page': !settingPassword }">
    <header class="auth-header">
      <BrandMark />
      <div class="auth-actions">
        <RouterLink class="settings-link" :aria-label="t('设置')" :title="t('设置')" :to="{ name: 'settings', query: { from: route.name === 'register' ? 'register' : 'login', next: route.query.next } }"><Settings :size="19" /><span>{{ t('设置') }}</span></RouterLink>
        <span class="switch-account"><span class="switch-hint">{{ settingPassword ? t('已有账号？') : t('还没有账号？') }}</span>
          <RouterLink :to="{ name: settingPassword ? 'login' : 'register', query: route.query }">
            {{ settingPassword ? t('去登录') : t('注册账号') }}<ArrowUpRight :size="15" />
          </RouterLink>
        </span>
      </div>
    </header>
    <main class="auth-spread">
      <BookSample />
      <section class="auth-form">
        <div class="heading-rule" aria-hidden="true"></div>
        <h1>{{ heading }}</h1>
        <p class="intro">{{ recovering ? t('请输入用户名、注册时的三个答案和新密码。') : registering ? t('保存你的翻译任务，在不同设备上继续阅读。') : t('上传英文电子书，阅读属于你的双语版本。') }}</p>
        <p v-if="deleted && !settingPassword" class="notice" role="status">{{ t('账号已注销。') }}</p>
        <p v-if="registeredUsername && !settingPassword" class="notice" role="status">{{ t('注册成功，请输入密码登录。') }}</p>
        <p v-if="resetUsername && !settingPassword" class="notice" role="status">{{ t('密码已重置，请使用新密码登录。') }}</p>
        <form novalidate @submit.prevent="submit">
          <label for="username">{{ t('用户名') }}</label>
          <div class="field"><UserRound /><input id="username" ref="nameInput" v-model="username" autocomplete="username"
            spellcheck="false" autocapitalize="none" :placeholder="t('输入用户名')" :aria-invalid="!!nameError"
            :aria-describedby="nameError ? 'name-error' : registering ? 'name-hint' : undefined" /></div>
          <p v-if="nameError" id="name-error" class="error" role="alert">{{ nameError }}</p>
          <p v-else-if="registering" id="name-hint" class="hint">{{ t('以英文字母开头，共 1–64 个字符，区分大小写。数字和半角符号可选，例如 reader 或 reader-01。') }}</p>
          <fieldset v-if="settingPassword" class="recovery-questions">
            <legend>{{ t('安全问题') }}</legend>
            <small v-if="registering">{{ t('请记住这三个答案，找回密码时须按原大小写填写。') }}</small>
            <div v-for="(question, index) in recoveryQuestions" :key="question">
              <label :for="'answer-' + index">{{ t(question) }}</label>
              <div class="field"><input :id="'answer-' + index" ref="answerInputs" v-model="answers[index]"
                type="password" autocomplete="off" maxlength="128" required
                :aria-invalid="checkConfirmation && !answers[index].trim()"
                :aria-describedby="checkConfirmation && !answers[index].trim() ? 'answer-error' : undefined" /></div>
            </div>
            <p v-if="checkConfirmation && missingAnswer >= 0" id="answer-error" class="error" role="alert">{{ t('请填写全部三个答案。') }}</p>
          </fieldset>
          <label for="password">{{ recovering ? t('新密码') : t('密码') }}</label>
          <div class="field"><LockKeyhole /><input id="password" ref="passwordInput" v-model="password"
            :type="visible ? 'text' : 'password'" :autocomplete="settingPassword ? 'new-password' : 'current-password'"
            :placeholder="t('输入密码')" :aria-invalid="!!passwordError" :aria-describedby="passwordError ? 'password-error' : settingPassword ? 'password-hint' : undefined" />
            <button type="button" class="icon-button" :aria-label="visible ? t('隐藏密码') : t('显示密码')" @click="visible = !visible">
              <component :is="visible ? EyeOff : Eye" :size="18" />
            </button>
          </div>
          <p v-if="passwordError" id="password-error" class="error" role="alert">{{ passwordError }}</p>
          <p v-else-if="settingPassword" id="password-hint" class="hint">{{ t('须包含大写字母、小写字母和数字。') }}</p>
          <template v-if="settingPassword">
            <label for="confirm-password">{{ t('确认密码') }}</label>
            <div class="field"><LockKeyhole /><input id="confirm-password" ref="confirmationInput" v-model="confirmation"
              type="password" autocomplete="new-password" required :aria-invalid="!!confirmationError"
              :aria-describedby="confirmationError ? 'confirmation-error' : undefined" /></div>
            <p v-if="confirmationError" id="confirmation-error" class="error" role="alert">{{ confirmationError }}</p>
          </template>
          <RouterLink v-if="!settingPassword" class="forgot-link" :to="{ name: 'recover', query: route.query }">{{ t('忘记密码？') }}</RouterLink>
          <p v-if="formError" class="error" role="alert">{{ formError }}</p>
          <button class="primary auth-submit" :disabled="busy">{{ busy ? t('正在提交…') : action }}<ArrowRight :size="18" /></button>
        </form>
      </section>
    </main>
  </div>
</template>
