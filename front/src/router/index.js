import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const routes = [
  { path: '/login',    name: 'login',    component: () => import('@/views/auth/LoginView.vue'),    meta: { public: true } },
  { path: '/register', name: 'register', component: () => import('@/views/auth/RegisterView.vue'), meta: { public: true } },

  // 탭 두 개
  { path: '/',      name: 'home',  component: () => import('@/views/UnitsView.vue') },
  { path: '/notes', name: 'notes', component: () => import('@/views/NotesView.vue') },

  // 새 문제: 유형 고르기 → 풀기 → 결과
  { path: '/quiz/setup',  name: 'quiz-setup',  component: () => import('@/views/quiz/QuizSetupView.vue') },
  { path: '/quiz/play',   name: 'quiz-play',   component: () => import('@/views/quiz/QuizPlayView.vue') },
  { path: '/quiz/result', name: 'quiz-result', component: () => import('@/views/quiz/QuizResultView.vue') },

  // 틀린 문제 다시 풀기
  { path: '/review/play', name: 'review-play', component: () => import('@/views/review/ReviewPlayView.vue') },
  { path: '/review/chat', name: 'review-chat', component: () => import('@/views/review/ChatView.vue') },

  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.checked) await auth.fetchMe()
  if (!to.meta.public && !auth.isLoggedIn) return { name: 'login' }
  if (to.meta.public && auth.isLoggedIn)   return { name: 'home' }
})

export default router
