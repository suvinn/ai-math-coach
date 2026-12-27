<!-- 📄 src/views/review/ReviewPlayView.vue -->
<!-- 오답 루프: 약점 유형 Top3를 유형별로 순서대로 진행.
     유형당: 보완1(s1, 하) → [정답: 보완2(mid, 중) | 오답: 해설+챗봇 → 보완2(s2, 하)]
           → 보완2 결과 무관하게 → 재도전(원래 틀린 문제) → 해설(틀렸을 때만) → 유형 완료
     CoachingView에서 quiz.setupReviewLoop()로 reviewSubtypes를 채우고 진입해야 한다. -->
<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useQuizStore } from '@/stores/quiz'
import { useToast } from '@/composables/useToast'
import api, { unwrap } from '@/api'
import FocusShell from '@/components/common/FocusShell.vue'
import QuizStem from '@/components/quiz/QuizStem.vue'
import OptionsBox from '@/components/common/OptionsBox.vue'
import QuizOption from '@/components/common/QuizOption.vue'
import InlineTex from '@/components/common/InlineTex.vue'
import ConditionBox from '@/components/common/ConditionBox.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import WdsField from '@/components/common/WdsField.vue'
import WdsIcon from '@/components/common/WdsIcon.vue'
import { parseCircledOptions, parseOptionPreamble } from '@/utils/circledOptions'
import { difficultyTone } from '@/utils/difficulty'
import { resumeKey } from '@/utils/reviewResume'

const STEP_LABEL = { s1: '보완 1단계', mid: '보완 2단계', s2: '보완 2단계', redo: '재도전' }

const router = useRouter()
const quiz   = useQuizStore()
const auth   = useAuthStore()
const { toast, showToast } = useToast()

if (!quiz.reviewSubtypes.length) router.replace('/quiz/coaching')

const loadingProblem = ref(true)
const submitting     = ref(false)
const originalWrongMap = ref({})

const currentStepKey = ref('s1')
const currentProblem = ref(null)
const answer          = ref('')
const selectedLabels  = ref([])
const revealed         = ref(false)
const lastResult       = ref(null)
const showSolution     = ref(false) // 틀리면 힌트부터 보여 주고, 학생이 누르면 정답과 해설을 연다
const subtypeDone      = ref(false)

const subtype = computed(() => quiz.reviewSubtypes[quiz.reviewSubtypeIdx])
const subtypeCount = computed(() => quiz.reviewSubtypes.length)
const isLastSubtype = computed(() => quiz.reviewSubtypeIdx >= subtypeCount.value - 1)

const mcOptions = computed(() =>
  currentProblem.value ? parseCircledOptions(currentProblem.value.question_with_options) : null
)
const optionPreamble = computed(() =>
  currentProblem.value
    ? parseOptionPreamble(currentProblem.value.question_with_options, currentProblem.value.question_text)
    : null
)
const isMulti = computed(() => !!currentProblem.value?.is_multi_answer)

// ─── 이어하기 저장 ────────────────────────────────────────────────
function saveResume() {
  if (!auth.user?.id) return
  const nextIdx = quiz.reviewSubtypeIdx + 1
  if (nextIdx >= quiz.reviewSubtypes.length) {
    localStorage.removeItem(resumeKey(auth.user.id))
    return
  }
  const payload = {
    parentSessionId: quiz.parentSessionId,
    reviewSubtypes:  quiz.reviewSubtypes,
    resumeFromIdx:   nextIdx,
  }
  localStorage.setItem(resumeKey(auth.user.id), JSON.stringify(payload))
}

function goHomeWithSave() {
  saveResume()
  quiz.reset()
  router.push('/')
}

onBeforeUnmount(() => {
  if (quiz.reviewReturnState) return
  if (!quiz.reviewSubtypes.length) return
  if (subtypeDone.value && isLastSubtype.value) return
  if (!auth.user?.id) return  // 로그아웃 중이면 저장 생략
  const payload = {
    parentSessionId: quiz.parentSessionId,
    reviewSubtypes:  quiz.reviewSubtypes,
    resumeFromIdx:   subtypeDone.value
      ? quiz.reviewSubtypeIdx + 1
      : quiz.reviewSubtypeIdx,
  }
  localStorage.setItem(resumeKey(auth.user.id), JSON.stringify(payload))
})
// ─────────────────────────────────────────────────────────────────

onMounted(async () => {
  try {
    const data = unwrap(await api.get(`/quiz/sessions/${quiz.parentSessionId}/wrong-answers`))
    originalWrongMap.value = Object.fromEntries(
      (data.wrong_problems || []).map((p) => [p.problem_id, p])
    )
  } catch {
    showToast('원본 오답 정보를 불러오지 못했어요', 'negative', 'circle-exclamation')
  }

  if (quiz.reviewReturnState) {
    const { stepKey, problem, result, answer: savedAnswer, showSolution: savedShow } = quiz.reviewReturnState
    quiz.reviewReturnState = null
    currentStepKey.value  = stepKey
    currentProblem.value  = problem
    answer.value          = savedAnswer
    loadingProblem.value  = false
    if (result) {
      reveal(result)
      showSolution.value = savedShow
    }
    return
  }

  await startSubtype()
})

async function startSubtype() {
  subtypeDone.value = false
  const s = subtype.value
  if (s?.s1) {
    await loadStep('s1', s.s1.problem_id)
  } else {
    await loadRedoStep()
  }
}

async function loadStep(stepKey, problemId) {
  currentStepKey.value = stepKey
  revealed.value   = false
  lastResult.value = null
  answer.value     = ''
  selectedLabels.value = []
  loadingProblem.value = true
  try {
    const res = await quiz.createAndLoad({
      problem_ids:       [problemId],
      parent_session_id: quiz.parentSessionId,
    })
    currentProblem.value = res.problems[0] || null
    if (!currentProblem.value) await loadRedoStep()
  } catch {
    showToast('문제를 불러오지 못했어요', 'negative', 'circle-exclamation')
  } finally {
    loadingProblem.value = false
  }
}

async function loadRedoStep() {
  currentStepKey.value  = 'redo'
  revealed.value        = false
  lastResult.value      = null
  answer.value          = ''
  selectedLabels.value  = []
  loadingProblem.value  = true

  const problemId = subtype.value?.originalProblemId
  currentProblem.value = (problemId && originalWrongMap.value[problemId]) || null

  if (!currentProblem.value && problemId) {
    try {
      const data = unwrap(
        await api.get(`/quiz/sessions/${quiz.parentSessionId}/redo-problem?problem_id=${encodeURIComponent(problemId)}`)
      )
      currentProblem.value = data
    } catch {
      // API 조회 실패 → 유형 완료 처리
    }
  }

  loadingProblem.value = false
  if (!currentProblem.value) subtypeDone.value = true
}

function isSelected(label) {
  return isMulti.value ? selectedLabels.value.includes(label) : answer.value === label
}

function selectOption(label) {
  if (revealed.value) return
  if (isMulti.value) {
    const i = selectedLabels.value.indexOf(label)
    if (i >= 0) selectedLabels.value.splice(i, 1)
    else selectedLabels.value.push(label)
    const order = mcOptions.value.map((o) => o.label)
    answer.value = selectedLabels.value
      .slice()
      .sort((a, b) => order.indexOf(a) - order.indexOf(b))
      .join(',')
  } else {
    answer.value = label
  }
}

function optionState(label) {
  if (!revealed.value) return isSelected(label) ? 'selected' : ''
  const correctLabels = (lastResult.value?.correctLabel || '').split(',').map((s) => s.trim())
  if (showSolution.value && correctLabels.includes(label)) return 'correct'
  if (label === answer.value) return 'wrong'
  return ''
}

function reveal(result) {
  lastResult.value   = result
  revealed.value     = true
  showSolution.value = result.isCorrect || !result.hint
}

async function submitCurrent() {
  if (!answer.value.trim()) {
    showToast('답을 입력해주세요', 'negative', 'circle-exclamation')
    return
  }
  if (currentStepKey.value === 'redo') {
    submitRedo()
    return
  }
  quiz.setAnswer(currentProblem.value.problem_id, answer.value.trim())
  submitting.value = true
  try {
    const res = await quiz.submit()
    const r = res.results[0]
    reveal({
      isCorrect:    r.is_correct,
      correctLabel: r.grading_answer || r.correct_answer,
      correctText:  r.correct_answer,
      explanation:  r.explanation,
      hint:         r.hint,
      wrongReason:  r.wrong_reason,
    })
  } catch (e) {
    showToast(e?.response?.data?.message || '제출에 실패했어요', 'negative', 'circle-exclamation')
  } finally {
    submitting.value = false
  }
}

function submitRedo() {
  const p = currentProblem.value
  const correctLabel = (p.grading_answer || p.answer || '').trim()
  let isCorrect
  if (p.is_multi_answer) {
    const submitted = new Set(answer.value.split(',').map((s) => s.trim()))
    const correctSet = new Set(correctLabel.split(',').map((s) => s.trim()))
    isCorrect = [...submitted].sort().join() === [...correctSet].sort().join()
  } else {
    isCorrect = answer.value.trim() === correctLabel
  }
  reveal({
    isCorrect,
    correctLabel,
    correctText: p.answer,
    explanation: p.explanation,
    hint:        p.hint,
    wrongReason: p.wrong_reasons?.[answer.value.trim()],
  })
}

function advance() {
  const s = subtype.value
  const wasCorrect = lastResult.value?.isCorrect

  if (currentStepKey.value === 's1') {
    if (wasCorrect) {
      const next = s.mid || s.s2
      if (next) return loadStep('mid', next.problem_id)
      return loadRedoStep()
    } else {
      const next = s.s2 || s.mid
      if (next) return loadStep('s2', next.problem_id)
      return loadRedoStep()
    }
  }

  if (currentStepKey.value === 'mid' || currentStepKey.value === 's2') {
    return loadRedoStep()
  }

  subtypeDone.value = true
}

function continueToNextSubtype() {
  if (auth.user?.id) localStorage.removeItem(resumeKey(auth.user.id))
  if (isLastSubtype.value) {
    router.push('/review/master')
  } else {
    quiz.reviewSubtypeIdx += 1
    startSubtype()
  }
}

function goChat() {
  quiz.reviewReturnState = {
    stepKey: currentStepKey.value,
    problem: currentProblem.value,
    result:  lastResult.value,
    answer:  answer.value,
    showSolution: showSolution.value,
  }
  quiz.chatContext = {
    sessionId: currentStepKey.value === 'redo' ? quiz.parentSessionId : quiz.sessionId,
    problem:   currentProblem.value,
    studentAnswer: answer.value,
  }
  router.push('/review/chat')
}
</script>

<template>
  <FocusShell title="보완 풀이" :toast="toast" :scroll-key="`${currentStepKey}-${currentProblem?.problem_id}-${revealed}`" @back="router.push('/quiz/coaching')">
    <template #topbar>
      <span class="count">유형 {{ quiz.reviewSubtypeIdx + 1 }} / {{ subtypeCount }} · {{ STEP_LABEL[currentStepKey] }}</span>
    </template>

    <div v-if="subtypeDone" class="center-msg">
      <div class="all-correct-ico">🎉</div>
      <div class="wds-headline-2" style="font-weight:700">{{ subtype?.problemSubtype }} 보완 학습 완료!</div>
      <div class="wds-body-2 assistive">{{ isLastSubtype ? '약점 유형을 모두 돌았어요' : '다음 약점 유형으로 넘어가요' }}</div>
    </div>

    <div v-else-if="loadingProblem" class="center-msg assistive">문제를 불러오는 중…</div>

    <div v-else-if="currentProblem" class="play-body">
      <div v-if="revealed" class="feedback-banner" :data-ok="lastResult.isCorrect">
        <WdsIcon :name="lastResult.isCorrect ? 'circle-check' : 'circle-exclamation'" :size="18" />
        <span class="wds-label-1" style="font-weight:700">
          {{ lastResult.isCorrect ? '정답이에요!' : '아쉽지만 틀렸어요' }}
        </span>
        <span v-if="!lastResult.isCorrect && showSolution" class="wds-caption-1">정답: <InlineTex :text="lastResult.correctLabel" /></span>
      </div>

      <div class="row" style="gap:6px; flex-wrap:wrap">
        <span class="play-badge play-badge--type">{{ currentProblem.problem_subtype }}</span>
        <span class="play-badge" :data-tone="difficultyTone(currentProblem.difficulty)">
          난이도 {{ currentProblem.difficulty }}
        </span>
      </div>

      <QuizStem :q="currentProblem" />

      <div v-if="currentProblem.assets?.length" class="play-assets">
        <div v-for="(asset, i) in currentProblem.assets" :key="i" class="play-asset">
          <img
            :src="asset.image_url"
            :alt="asset.asset_role"
            @error="$event.target.closest('.play-asset').style.display='none'"
          />
        </div>
      </div>

      <div v-if="mcOptions" class="stack-8">
        <div v-if="isMulti" class="wds-caption-1 assistive">정답을 모두 고르세요 (복수 선택)</div>
        <ConditionBox v-if="optionPreamble" :text="optionPreamble" />
        <QuizOption
          v-for="(opt, i) in mcOptions"
          :key="opt.label"
          :index="i"
          :label="opt.label"
          :state="optionState(opt.label)"
          @click="selectOption(opt.label)"
        >
          <InlineTex :text="opt.text" />
        </QuizOption>
      </div>

      <template v-else>
        <div v-if="currentProblem.question_with_options" class="play-options">
          <OptionsBox :text="currentProblem.question_with_options" />
        </div>
        <div class="answer-box">
          <div class="field-label">정답 입력</div>
          <WdsField
            v-model="answer"
            :disabled="revealed"
            :placeholder="isMulti ? '예: ①,④' : '답을 입력하세요'"
            @enter="submitCurrent"
          />
        </div>
      </template>

      <div v-if="revealed && !lastResult.isCorrect" class="explain-box stack-12">
        <template v-if="showSolution">
          <div class="wds-label-1" style="font-weight:700">해설</div>
          <div class="explain-text wds-body-2"><InlineTex :text="lastResult.explanation" /></div>
        </template>
        <template v-else>
          <div class="wds-label-1" style="font-weight:700">힌트</div>
          <div v-if="lastResult.wrongReason" class="explain-text wds-body-2"><InlineTex :text="lastResult.wrongReason" /></div>
          <div class="explain-text wds-body-2"><InlineTex :text="lastResult.hint" /></div>
        </template>
        <div class="chat-btn-row">
          <button v-if="!showSolution" class="chat-btn" @click="showSolution = true">
            <span class="wds-caption-1" style="color:var(--suql-accent); font-weight:600">정답과 해설 보기</span>
          </button>
          <button class="chat-btn" @click="goChat">
            <WdsIcon name="sparkle" :size="15" color="var(--suql-accent)" />
            <span class="wds-caption-1" style="color:var(--suql-accent); font-weight:600">AI에게 질문하기</span>
          </button>
          <button class="chat-btn" @click="router.push(`/problems/${currentProblem.problem_id}/posts`)">
            <WdsIcon name="message" :size="15" color="var(--suql-accent)" />
            <span class="wds-caption-1" style="color:var(--suql-accent); font-weight:600">토론</span>
          </button>
        </div>
      </div>
    </div>

    <template #foot>
      <div v-if="subtypeDone" class="play-foot">
        <WdsButton
          v-if="!isLastSubtype"
          variant="secondary"
          size="large"
          @click="goHomeWithSave"
        >
          홈으로
        </WdsButton>
        <WdsButton variant="primary" size="large" block icon-right="arrow-right" @click="continueToNextSubtype">
          {{ isLastSubtype ? '결과 보기' : '다음 유형으로' }}
        </WdsButton>
      </div>
      <div v-else-if="currentProblem" class="play-foot">
        <WdsButton
          v-if="!revealed"
          variant="primary" size="large" block
          :disabled="submitting"
          @click="submitCurrent"
        >
          {{ submitting ? '제출 중…' : '제출하기' }}
        </WdsButton>
        <WdsButton v-else variant="primary" size="large" block icon-right="arrow-right" @click="advance">
          {{ currentStepKey === 'redo' ? '완료' : '다음' }}
        </WdsButton>
      </div>
    </template>
  </FocusShell>
</template>

<style scoped>
.count { font: var(--weight-semibold) 13px/1 var(--font-sans); color: var(--label-alternative); }
.center-msg {
  display: flex; flex-direction: column; align-items: center;
  gap: 12px; padding: 80px 0; text-align: center;
}
.all-correct-ico { font-size: 48px; }
.play-body { display: flex; flex-direction: column; gap: 18px; }
.feedback-banner {
  display: flex; align-items: center; gap: 8px;
  padding: 12px 16px; border-radius: 14px;
}
.feedback-banner[data-ok="true"]  { background: var(--green-99); color: var(--status-positive); }
.feedback-banner[data-ok="false"] { background: var(--red-99);   color: var(--status-negative); }
.play-badge {
  padding: 5px 10px; border-radius: var(--radius-full);
  font: var(--weight-semibold) 12px/1 var(--font-sans);
  background: var(--fill-normal); color: var(--label-alternative);
}
.play-badge--type { background: var(--blue-99); color: var(--suql-accent); }
.play-badge[data-tone='positive']   { background: var(--green-99);  color: var(--status-positive); }
.play-badge[data-tone='cautionary'] { background: var(--orange-99); color: var(--status-cautionary); }
.play-badge[data-tone='negative']   { background: var(--red-99);    color: var(--status-negative); }
.play-assets { display: flex; flex-direction: column; gap: 10px; }
.play-asset { display: flex; flex-direction: column; gap: 6px; }
.play-asset img { max-width: 100%; border-radius: 12px; box-shadow: inset 0 0 0 1px var(--line-normal-normal); }
.play-options {
  background: var(--fill-alternative); border-radius: 14px; padding: 16px;
  font: var(--weight-regular) 14px/1.7 var(--font-sans); color: var(--label-normal); white-space: pre-wrap;
}
.answer-box { display: flex; flex-direction: column; gap: 8px; }
.field-label { font: var(--weight-semibold) 13px/1 var(--font-sans); color: var(--label-alternative); }
.explain-box {
  padding: 16px; border-radius: 16px;
  box-shadow: inset 0 0 0 1px var(--line-normal-normal);
}
.explain-text {
  padding: 12px; background: var(--fill-alternative); border-radius: 12px;
  line-height: 1.7; white-space: pre-wrap;
}
.chat-btn {
  display: flex; align-items: center; gap: 6px;
  padding: 8px 12px; border-radius: 10px; border: none; background: var(--blue-99);
  cursor: pointer; align-self: flex-start;
}
.chat-btn:hover { background: var(--blue-95, #e8f0ff); }
.chat-btn-row { display: flex; gap: 8px; }
.play-foot { display: flex; gap: 10px; }

@media (max-width: 760px) {
  .count { font-size: 12px; white-space: nowrap; }
  .feedback-banner { flex-wrap: wrap; }
  .chat-btn { min-height: 44px; }
}
</style>