// 📄 src/stores/quiz.js
import { defineStore } from 'pinia'
import { ref } from 'vue'
import api, { unwrap } from '@/api'

export const useQuizStore = defineStore('quiz', () => {
  const sessionId    = ref(null)   // 현재 세션 id
  const problems     = ref([])     // [{ order, problem_id, ... }]
  const answers      = ref({})     // { [problem_id]: user_answer }
  const submitResult = ref(null)   // submit 응답 data
  const isHomework   = ref(false)  // 숙제는 답을 고를 때마다 서버에 저장한다

  // 다시 풀기: [{ subtype, problemId, sessionId }]. sessionId는 그 문제를 틀린 세션이다.
  const reviewItems = ref([])
  const reviewIdx   = ref(0)

  const chatContext       = ref(null)   // ChatView용 { sessionId, problem, studentAnswer }
  const reviewReturnState = ref(null)   // 챗봇에서 돌아올 때 되살릴 화면 상태

  function startReview(items) {
    reviewItems.value       = items
    reviewIdx.value         = 0
    reviewReturnState.value = null
  }

  /** 방금 낸 숙제에서 틀린 문제를 다시 푼다. 비슷한 새 문제는 선생님이 보충으로 낸다. */
  function startReviewFromResult() {
    startReview(submitResult.value.results.filter((r) => !r.is_correct).map((r) => (
      { subtype: r.problem_subtype, problemId: r.problem_id, sessionId: sessionId.value }
    )))
  }

  async function createAndLoad(payload) {
    return load(unwrap(await api.post('/quiz/sessions', payload)).session_id)
  }

  /** 전에 풀다 만 숙제면 그때 고른 답을 그대로 불러온다. */
  async function load(id, { homework = false } = {}) {
    const loaded = unwrap(await api.get(`/quiz/sessions/${id}/problems`))
    sessionId.value    = id
    problems.value     = loaded.problems || []
    answers.value      = Object.fromEntries(
      problems.value.filter((p) => p.draft_answer).map((p) => [p.problem_id, p.draft_answer])
    )
    submitResult.value = null
    isHomework.value   = homework
    return problems.value
  }

  function setAnswer(problemId, userAnswer) {
    if (answers.value[problemId] === userAnswer) return
    answers.value = { ...answers.value, [problemId]: userAnswer }
    if (isHomework.value) {
      // 저장하지 못해도 답은 화면에 남아 있고, 제출할 때 모두 보낸다.
      api.post(`/quiz/sessions/${sessionId.value}/draft`, { problem_id: problemId, user_answer: userAnswer }).catch(() => {})
    }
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
    isHomework.value   = false
    chatContext.value  = null
    startReview([])
  }

  return {
    sessionId, problems, answers, submitResult, isHomework,
    reviewItems, reviewIdx, startReview, startReviewFromResult,
    chatContext, reviewReturnState,
    createAndLoad, load, setAnswer, submit, reset,
  }
})
