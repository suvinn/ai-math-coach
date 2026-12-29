// 📄 src/stores/auth.js
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import api, { unwrap } from '@/api'
import { turnOffPush } from '@/composables/usePush'

export const useAuthStore = defineStore('auth', () => {
  const user = ref(null)      // { username, name, is_teacher }
  const checked = ref(false)  // 최초 /auth/me 확인 완료 여부

  const isLoggedIn = computed(() => !!user.value)

  async function login(username, password) {
    const res = await api.post('/auth/login', { username, password })
    user.value = unwrap(res)
    return user.value
  }

  async function register(username, password, name, signupCode) {
    return unwrap(await api.post('/auth/register', {
      username, password, first_name: name, signup_code: signupCode,
    }))
  }

  // 'open' | 'code' | 'closed' — 확인하지 못하면 가입 버튼을 숨긴다
  async function signupMode() {
    try { return unwrap(await api.get('/auth/register')).mode } catch { return 'closed' }
  }

  async function logout() {
    await turnOffPush()
    try { await api.post('/auth/logout') } finally { user.value = null }
  }

  async function fetchMe() {
    try {
      const res = await api.get('/auth/me')
      user.value = unwrap(res)
    } catch {
      user.value = null
    } finally {
      checked.value = true
    }
  }

  return { user, checked, isLoggedIn, login, register, signupMode, logout, fetchMe }
})