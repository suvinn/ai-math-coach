// 📄 src/stores/quiz.js
import { defineStore } from 'pinia'
import { ref } from 'vue'
import api, { unwrap } from '@/api'

export const useQuizStore = defineStore('quiz', () => {
  const sessionId    = ref(null)   // 현재 세션 id
  const problems     = ref([])     // [{ order, problem_id, ... }]
  const answers      = ref({})     // { [problem_id]: user_answer }
  const submitResult = ref(null)   // submit 응답 data

  // 다시 풀기: [{ subtype, problemId, sessionId, s1, mid, s2 }]
  // problemId는 틀렸던 문제, sessionId는 그 문제를 틀린 세션.
  // s1/mid/s2는 먼저 풀어 볼 비슷한 문제 { problem_id, difficulty } | null
  const reviewItems = ref([])
  const reviewIdx   = ref(0)

  const chatContext       = ref(null)   // ChatView용 { sessionId, problem, studentAnswer }
  const reviewReturnState = ref(null)   // 챗봇에서 돌아올 때 되살릴 화면 상태

  function startReview(items) {
    reviewItems.value       = items
    reviewIdx.value         = 0
    reviewReturnState.value = null
  }

  /** 방금 푼 세션에서 많이 틀린 유형 3개: 비슷한 문제를 풀고 틀렸던 문제로 돌아온다. */
  async function startReviewFromSession() {
    const from = sessionId.value
    const report = unwrap(await api.get(`/quiz/sessions/${from}/recommendations`))
    startReview(report.weak_subtypes.map((weak) => {
      const similar = report.recommendations.filter((r) => r.rank === weak.rank)
      const s1  = similar[0] || null
      const mid = similar.slice(1).find((r) => r.difficulty === '중') || null
      const s2  = similar.find((r) => r !== s1 && r !== mid) || null
      return { subtype: weak.problem_subtype, problemId: weak.original_problem_id, sessionId: from, s1, mid, s2 }
    }))
  }

  async function createAndLoad(payload) {
    const created = unwrap(await api.post('/quiz/sessions', payload))
    const loaded  = unwrap(await api.get(`/quiz/sessions/${created.session_id}/problems`))
    sessionId.value    = created.session_id
    problems.value     = loaded.problems || []
    answers.value      = {}
    submitResult.value = null
    return problems.value
  }

  function setAnswer(problemId, userAnswer) {
    answers.value = { ...answers.value, [problemId]: userAnswer }
  }

  async function submit() {
    submitResult.value = unwrap(await api.post(`/quiz/sessions/${sessionId.value}/submit`, {
      answers: problems.value.map((p) => ({
        problem_id:  p.problem_id,
        user_answer: answers.value[p.problem_id] ?? '',
      })),
    }))
    return submitResult.value
  }

  function reset() {
    sessionId.value    = null
    problems.value     = []
    answers.value      = {}
    submitResult.value = null
    chatContext.value  = null
    startReview([])
  }

  return {
    sessionId, problems, answers, submitResult,
    reviewItems, reviewIdx, startReview, startReviewFromSession,
    chatContext, reviewReturnState,
    createAndLoad, setAnswer, submit, reset,
  }
})
