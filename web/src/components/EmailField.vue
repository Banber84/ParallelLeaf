<!-- @contributor QiHao -->
<script setup lang="ts">
import { ref } from 'vue'
import { Mail } from '@lucide/vue'
import { t } from '../i18n/messages'

const props = defineProps<{ id: string; label: string; disabled: boolean; maskedEmail?: string | null }>()
const email = defineModel<string>({ required: true })
const input = ref<HTMLInputElement>()
const error = ref('')

function validate() {
  const address = email.value.trim()
  const [local, domain] = address.split('@')
  error.value = ''
  if (!address || !input.value?.validity.valid || !domain?.includes('.') || /^\.|\.$|\.\./.test(local) || local.length > 64) {
    error.value = t('请输入有效的邮箱地址。')
  } else if (props.maskedEmail && (local[0] + '***@' + domain).toLowerCase() !== props.maskedEmail.toLowerCase()) {
    error.value = t('请输入当前账号绑定的完整邮箱地址。')
  }
  return !error.value
}
defineExpose({ validate, focus: () => input.value?.focus() })
</script>

<template>
  <div class="email-field">
    <label :for="id">{{ label }}</label>
    <div class="field">
      <Mail aria-hidden="true" />
      <input :id="id" ref="input" v-model="email" type="email" required autocomplete="email"
        autocapitalize="none" spellcheck="false" maxlength="254" placeholder="reader@example.com"
        :disabled="disabled" :aria-invalid="!!error" :aria-describedby="error ? id + '-error' : undefined"
        @input="error = ''" />
    </div>
    <p v-if="error" :id="id + '-error'" class="error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
label { display: block; margin: .5rem 0 .4rem; font-weight: 600; }
input { width: 100%; }
.error { margin-top: .4rem; }
</style>
