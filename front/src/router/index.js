import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const routes = [
  { path: '/login',    name: 'login',    component: () => import('@/views/auth/LoginView.vue'),    meta: { public: true } },
  { path: '/register', name: 'register', component: () => import('@/views/auth/RegisterView.vue'), meta: { public: true } },

  // 탭 두 개
  { path: '/',      name: 'home',  component: () => import('@/views/HomeworkListView.vue') },
  { path: '/notes', name: 'notes', component: () => import('@/views/NotesView.vue') },

  // 숙제: 풀기 → 결과
  { path: '/quiz/play',   name: 'quiz-play',   component: () => import('@/views/quiz/QuizPlayView.vue') },
  { path: '/quiz/result', name: 'quiz-result', component: () => import('@/views/quiz/QuizResultView.vue') },

  // 틀린 문제 다시 풀기
  { path: '/review/play', name: 'review-play', component: () => import('@/views/review/ReviewPlayView.vue') },
  { path: '/review/chat', name: 'review-chat', component: () => import('@/views/review/ChatView.vue') },

  // 선생님 (관리자 계정)
  { path: '/teacher',                       name: 'students',     component: () => import('@/views/teacher/StudentsView.vue'),    meta: { teacher: true } },
  { path: '/teacher/students/:id',          name: 'student',      component: () => import('@/views/teacher/StudentView.vue'),     meta: { teacher: true } },
  { path: '/teacher/students/:id/homework', name: 'homework-new', component: () => import('@/views/teacher/HomeworkNewView.vue'), meta: { teacher: true } },
  { path: '/teacher/homework/:id',          name: 'homework',     component: () => import('@/views/teacher/HomeworkView.vue'),    meta: { teacher: true } },
  { path: '/teacher/reports/:id',           name: 'report',       component: () => import('@/views/teacher/ReportView.vue'),      meta: { teacher: true } },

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
  if (!auth.isLoggedIn) return
  // 선생님은 선생님 화면만, 학생은 학생 화면만 쓴다.
  const home = auth.user.is_teacher ? 'students' : 'home'
  if (to.meta.public || !!to.meta.teacher !== !!auth.user.is_teacher) return { name: home }
})

export default router
