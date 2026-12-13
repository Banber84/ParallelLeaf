<!-- @contributor QiHao -->
<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { auth } from '../api/auth'
import { ApiError, errorText } from '../api/client'
import { useSession } from '../composables/useSession'
import { t } from '../i18n/messages'
import EmailField from './EmailField.vue'

const props = defineProps<{
  action: 'bind' | 'change' | 'reset'
  registration?: { email: string; password: string }
  maskedEmail?: string | null
}>()
const emit = defineEmits<{ verified: []; expired: [] }>()
const busy = defineModel<boolean>('busy', { required: true })
const reset = computed(() => props.action === 'reset')
const change = computed(() => props.action === 'change')
const prefix = computed(() => props.action + '-')
const email = ref(props.registration?.email ?? '')
const address = computed(() => email.value.trim())
const emailField = ref<InstanceType<typeof EmailField>>()
const password = ref(props.registration?.password ?? '')
const oldCode = ref('')
const code = ref('')
const newPassword = ref('')
const confirmation = ref('')
const sent = ref(false)
const sending = ref(false)
const error = ref('')
const submitLabel = computed(() => {
  if (sending.value === false && busy.value) return t('正在提交…')
  if (props.registration) return t('验证并进入书房')
  if (reset.value) return props.maskedEmail ? t('修改密码') : t('重置密码')
  return change.value ? t('更改邮箱') : t('绑定邮箱')
})
const { user, emailCooldownUntil } = useSession()
const deadline = user.value ? emailCooldownUntil : ref(0)
const seconds = ref(0)
const controller = new AbortController()
const { signal } = controller
onScopeDispose(() => controller.abort())

watch(deadline, (until, _, onCleanup) => {
  const remaining = () => Math.max(0, Math.ceil((until - Date.now()) / 1000))
  seconds.value = remaining()
  if (!seconds.value) return
  const timer = window.setInterval(() => {
    seconds.value = remaining()
    if (!seconds.value) window.clearInterval(timer)
  }, 1000)
  onCleanup(() => window.clearInterval(timer))
}, { immediate: true })

watch(address, () => {
  sent.value = false
  code.value = oldCode.value = error.value = ''
})

async function submit(send: boolean) {
  if (busy.value || (send && seconds.value)) return
  error.value = ''
  if (!emailField.value?.validate()) {
    emailField.value?.focus()
    return
  }
  if (!reset.value && !password.value) error.value = t('请输入当前密码。')
  else if (!send) {
    if (!/^\d{6}$/.test(code.value) || (change.value && !/^\d{6}$/.test(oldCode.value))) {
      error.value = t('验证码须为 6 位数字。')
    } else if (reset.value) {
      if (!/[A-Z]/.test(newPassword.value) || !/[a-z]/.test(newPassword.value) || !/[0-9]/.test(newPassword.value)) {
        error.value = t('密码需同时包含大写字母、小写字母和数字。')
      } else if (newPassword.value !== confirmation.value) error.value = t('两次输入的密码不一致。')
    }
  }
  if (error.value) return
  busy.value = true
  sending.value = send
  try {
    if (props.action === 'reset') {
      if (send) await auth.sendResetCode(address.value, signal)
      else await auth.resetByEmail(address.value, code.value, newPassword.value, signal)
    } else {
      const binding = { action: props.action, email: address.value, password: password.value }
      if (send) await auth.sendBindingCode(binding, signal)
      else await auth.confirmBinding(binding, code.value, oldCode.value, signal)
    }
    if (signal.aborted) return
    if (send) {
      sent.value = true
      code.value = oldCode.value = ''
      deadline.value = Date.now() + 60000
    } else {
      emit('verified')
    }
  } catch (cause) {
    if (signal.aborted) return
    error.value = errorText(cause)
    if (cause instanceof ApiError) {
      if (props.registration && cause.code === 'AUTH_REQUIRED') emit('expired')
      if (send && ['EMAIL_RATE_LIMITED', 'MAIL_DELIVERY_FAILED'].includes(cause.code)) {
        deadline.value = Date.now() + 60000
      }
    }
  } finally {
    sending.value = false
    busy.value = false
  }
}

onMounted(() => {
  if (props.registration) void submit(true)
})
</script>

<template>
  <form class="email-form" novalidate @submit.prevent="submit(false)">
    <EmailField :id="prefix + 'email'" ref="emailField" v-model="email" :disabled="busy"
      :label="change ? t('新邮箱') : reset ? t('已绑定邮箱') : t('邮箱')" :masked-email="reset ? maskedEmail : null" />
    <template v-if="!reset && !registration">
      <label :for="prefix + 'password'">{{ t('当前密码') }}</label>
      <div class="field">
        <input :id="prefix + 'password'" v-model="password" type="password" required autocomplete="current-password" :disabled="busy" />
      </div>
    </template>
    <label :for="prefix + 'code'">{{ change ? t('新邮箱验证码') : t('邮箱验证码') }}</label>
    <div class="code-row">
      <div class="field">
        <input :id="prefix + 'code'" v-model="code" required maxlength="6" inputmode="numeric"
          autocomplete="one-time-code" :placeholder="t('6 位数字')" :disabled="busy" />
      </div>
      <button type="button" :disabled="busy || seconds > 0" @click="submit(true)">
        {{ sending ? t('发送中…') : seconds ? t('{seconds} 秒后重发', { seconds }) : sent ? t('重新发送') : t('发送验证码') }}
      </button>
    </div>
    <template v-if="change">
      <label for="old-code">{{ t('原邮箱验证码') }}</label>
      <div class="field">
        <input id="old-code" v-model="oldCode" required maxlength="6" inputmode="numeric"
          autocomplete="off" :placeholder="t('6 位数字')" :disabled="busy" />
      </div>
    </template>
    <p v-if="sent" class="hint" role="status">{{ reset ? t('若该邮箱已绑定且未超出发送次数，你将收到验证码，10 分钟内有效。')
      : change ? t('验证码已发往新旧邮箱，10 分钟内有效。') : t('验证码已发送，10 分钟内有效。') }}</p>
    <template v-if="reset">
      <label for="new-password">{{ t('新密码') }}</label>
      <div class="field">
        <input id="new-password" v-model="newPassword" required type="password" autocomplete="new-password" aria-describedby="password-rule" />
      </div>
      <small id="password-rule">{{ t('须包含大写字母、小写字母和数字。') }}</small>
      <label for="confirm-password">{{ t('确认密码') }}</label>
      <div class="field">
        <input id="confirm-password" v-model="confirmation" required type="password" autocomplete="new-password" />
      </div>
    </template>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button class="primary" :disabled="busy">{{ submitLabel }}</button>
  </form>
</template>

<style scoped>
.email-form { display: grid; gap: .4rem; margin-top: 1rem; grid-template-columns: minmax(0, 1fr); }
label { margin-top: .5rem; font-weight: 600; }
.field, input { min-width: 0; width: 100%; }
.code-row { display: flex; gap: .55rem; }
.code-row button { flex: none; padding-inline: .7rem; font-size: .88rem; }
.code-row button:disabled { color: var(--muted); background: var(--soft); opacity: 1; }
.primary { justify-self: start; margin-top: .9rem; }
.auth-form .primary { width: 100%; }
</style>
