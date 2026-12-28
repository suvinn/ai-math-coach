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

const name            = ref('')
const username        = ref('')
const password        = ref('')
const passwordConfirm = ref('')
const signupCode      = ref('')
const needsCode       = ref(false)   // 초대 코드가 있어야 가입할 수 있는 서버인지
const loading         = ref(false)

onMounted(async () => {
  const mode = await auth.signupMode()
  if (mode === 'closed') return router.replace('/login')
  needsCode.value = mode === 'code'
})

function problem() {
  if (needsCode.value && !signupCode.value.trim()) return '선생님께 받은 초대 코드를 입력해 주세요'
  if (!name.value.trim() || !username.value.trim() || !password.value) return '모든 칸을 입력해 주세요'
  if (password.value !== passwordConfirm.value) return '비밀번호가 서로 달라요'
  return ''
}

async function onRegister() {
  const message = problem()
  if (message) return showToast(message, 'negative', 'circle-exclamation')
  loading.value = true
  try {
    await auth.register(username.value, password.value, name.value, signupCode.value.trim())
    await auth.login(username.value, password.value)
    router.push('/')
  } catch (e) {
    const data = e?.response?.data?.message
    // 아이디 형식이나 중복 오류는 { username: ['...'] } 모양으로 온다.
    const text = typeof data === 'string' ? data : Object.values(data || {}).flat()[0]
    showToast(text || '가입하지 못했어요', 'negative', 'circle-exclamation')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <AuthShell :toast="toast">
    <form class="stack-16" @submit.prevent="onRegister">
      <WdsField v-if="needsCode" v-model="signupCode" label="초대 코드" placeholder="선생님께 받은 코드" />
      <WdsField v-model="name" label="이름" placeholder="이름을 써 주세요" autocomplete="name" />
      <WdsField v-model="username" label="아이디" autocomplete="username" />
      <WdsField v-model="password" label="비밀번호" type="password" autocomplete="new-password" />
      <WdsField v-model="passwordConfirm" label="비밀번호 확인" type="password" autocomplete="new-password" />
      <WdsButton type="submit" block :disabled="loading">{{ loading ? '가입 중…' : '가입하기' }}</WdsButton>
      <WdsButton variant="text" block @click="router.push('/login')">로그인으로 돌아가기</WdsButton>
    </form>
  </AuthShell>
</template>
