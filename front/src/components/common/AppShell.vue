<script setup>
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useQuizStore } from '@/stores/quiz'
import Logo from './Logo.vue'
import Toast from './Toast.vue'
import WdsIcon from './WdsIcon.vue'

// 학생이 돌아다니는 화면의 틀. 탭은 휴대폰에서는 아래에, 넓은 화면에서는 위에 놓인다.
defineProps({
  toast: { type: Object, default: null },
  tabs:  { type: Boolean, default: true },   // 선생님 화면에는 탭이 없다
})

const TABS = [
  { to: '/',      label: '숙제',      icon: 'write' },
  { to: '/notes', label: '오답 노트', icon: 'document' },
]

const router = useRouter()
const auth = useAuthStore()
const quiz = useQuizStore()

async function logout() {
  await auth.logout()
  quiz.reset()
  router.push('/login')
}
</script>

<template>
  <div class="app-shell">
    <header class="app-topbar">
      <!-- 선생님 계정은 라우터가 '/'에서 학생 목록으로 보낸다. -->
      <router-link to="/" class="app-home" aria-label="MathCoach 메인 화면으로"><Logo /></router-link>
      <button class="app-logout" @click="logout">로그아웃</button>
    </header>

    <nav v-if="tabs" class="app-tabs" aria-label="메뉴">
      <router-link v-for="t in TABS" :key="t.to" :to="t.to" class="app-tab" exact-active-class="on">
        <WdsIcon :name="t.icon" :size="22" />
        {{ t.label }}
      </router-link>
    </nav>

    <main class="app-main">
      <slot />
    </main>

    <Toast :toast="toast" />
  </div>
</template>
