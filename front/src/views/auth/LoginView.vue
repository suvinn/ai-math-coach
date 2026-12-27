<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useToast } from '@/composables/useToast'
import AuthShell from '@/components/common/AuthShell.vue'
import WdsField from '@/components/common/WdsField.vue'
import WdsButton from '@/components/common/WdsButton.vue'

const router = useRouter()
const auth = useAuthStore()
const { toast, showToast } = useToast()

const username = ref('')
const password = ref('')
const loading = ref(false)
const canSignup = ref(false)
onMounted(async () => { canSignup.value = (await auth.signupMode()) !== 'closed' })

async function onLogin() {
  if (!username.value || !password.value) {
    showToast('아이디와 비밀번호를 입력해 주세요', 'negative', 'circle-exclamation')
    return
  }
  loading.value = true
  try {
    await auth.login(username.value, password.value)
    router.push('/')
  } catch (e) {
    showToast(e?.response?.data?.message || '로그인하지 못했어요', 'negative', 'circle-exclamation')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthShell :toast="toast">
    <form class="stack-16" @submit.prevent="onLogin">
      <WdsField v-model="username" label="아이디" autocomplete="username" />
      <WdsField v-model="password" label="비밀번호" type="password" autocomplete="current-password" />
      <WdsButton type="submit" block :disabled="loading">{{ loading ? '로그인 중…' : '로그인' }}</WdsButton>
      <WdsButton v-if="canSignup" variant="text" block @click="router.push('/register')">회원가입</WdsButton>
    </form>
  </AuthShell>
</template>
