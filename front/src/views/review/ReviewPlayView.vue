<!-- 📄 src/views/review/ReviewPlayView.vue -->
<!-- 틀린 문제 다시 풀기. quiz.reviewItems에 담긴 문제를 차례로 푼다.
     방금 푼 세션에서 왔으면: 비슷한 문제 1 → 비슷한 문제 2 → 틀렸던 문제
     오답 노트에서 왔으면:   틀렸던 문제만
     다시 푼 기록도 서버에 남아 오답 노트에 반영된다. -->
<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useQuizStore } from '@/stores/quiz'
import { useToast } from '@/composables/useToast'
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

const STEP_LABEL = { s1: '비슷한 문제 1', mid: '비슷한 문제 2', s2: '비슷한 문제 2', redo: '틀렸던 문제' }

const router = useRouter()
const quiz   = useQuizStore()
const { toast, showToast } = useToast()

if (!quiz.reviewItems.length) router.replace('/notes')

const loadingProblem = ref(true)
const submitting     = ref(false)

const currentStepKey = ref('redo')
const currentProblem = ref(null)
const answer         = ref('')
const selectedLabels = ref([])
const revealed       = ref(false)
const lastResult     = ref(null)
const showSolution   = ref(false) // 틀리면 힌트부터 보여 주고, 학생이 누르면 정답과 해설을 연다
const itemDone       = ref(false)

const item   = computed(() => quiz.reviewItems[quiz.reviewIdx])
const isLast = computed(() => quiz.reviewIdx >= quiz.reviewItems.length - 1)

const mcOptions = computed(() =>
  currentProblem.value ? parseCircledOptions(currentProblem.value.question_with_options) : null
)
const optionPreamble = computed(() =>
  currentProblem.value
    ? parseOptionPreamble(currentProblem.value.question_with_options, currentProblem.value.question_text)
    : null
)
const isMulti = computed(() => !!currentProblem.value?.is_multi_answer)

onMounted(() => {
  const saved = quiz.reviewReturnState
  if (!saved) return startItem()
  // 챗봇에서 돌아왔으면 보던 화면을 되살린다.
  quiz.reviewReturnState = null
  currentStepKey.value = saved.stepKey
  currentProblem.value = saved.problem
  answer.value         = saved.answer
  loadingProblem.value = false
  reveal(saved.result)
  showSolution.value   = saved.showSolution
})

function startItem() {
  itemDone.value = false
  if (!item.value) return
  return item.value.s1 ? loadStep('s1', item.value.s1.problem_id) : loadStep('redo', item.value.problemId)
}

async function loadStep(stepKey, problemId) {
  currentStepKey.value = stepKey
  currentProblem.value = null
  revealed.value       = false
  lastResult.value     = null
  answer.value         = ''
  selectedLabels.value = []
  loadingProblem.value = true
  try {
    const [problem] = await quiz.createAndLoad({ problem_ids: [problemId], parent_session_id: item.value.sessionId })
    currentProblem.value = problem
  } catch {
    showToast('문제를 불러오지 못했어요', 'negative', 'circle-exclamation')
  } finally {
    loadingProblem.value = false
  }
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
  quiz.setAnswer(currentProblem.value.problem_id, answer.value.trim())
  submitting.value = true
  try {
    const res = await quiz.submit()
    const r = res.results[0]
    reveal({
      isCorrect:    r.is_correct,
      correctLabel: r.grading_answer || r.correct_answer,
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

function advance() {
  const { s1, mid, s2, problemId } = item.value
  if (currentStepKey.value === 'redo') {
    itemDone.value = true
    return
  }
  if (currentStepKey.value === 's1' && s1) {
    // 맞히면 조금 더 어려운 문제, 틀리면 같은 난이도 문제
    const next = lastResult.value.isCorrect ? mid || s2 : s2 || mid
    if (next) return loadStep(next === mid ? 'mid' : 's2', next.problem_id)
  }
  return loadStep('redo', problemId)
}

function nextItem() {
  if (isLast.value) return router.push('/notes')
  quiz.reviewIdx += 1
  startItem()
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
    sessionId: quiz.sessionId,
    problem:   currentProblem.value,
    studentAnswer: answer.value,
  }
  router.push('/review/chat')
}
</script>

<template>
  <FocusShell title="다시 풀기" :toast="toast" :scroll-key="`${currentStepKey}-${currentProblem?.problem_id}-${revealed}`" @back="router.push('/notes')">
    <template #topbar>
      <span class="count">{{ quiz.reviewIdx + 1 }} / {{ quiz.reviewItems.length }} · {{ STEP_LABEL[currentStepKey] }}</span>
    </template>

    <div v-if="itemDone" class="center-msg">
      <WdsIcon
        :name="lastResult.isCorrect ? 'circle-check' : 'circle-exclamation'" :size="44"
        :color="lastResult.isCorrect ? 'var(--status-positive)' : 'var(--label-assistive)'"
      />
      <div class="wds-headline-2">{{ item.subtype }}</div>
      <div class="wds-body-2 assistive">
        {{ lastResult.isCorrect ? '틀렸던 문제를 다시 맞혔어요.' : '아직 어려운 문제예요. 오답 노트에 남겨 둘게요.' }}
      </div>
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

      <div v-if="revealed" class="explain-box stack-12">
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
            <span class="wds-caption-1" style="color:var(--accent); font-weight:600">정답과 해설 보기</span>
          </button>
          <button class="chat-btn" @click="goChat">
            <WdsIcon name="sparkle" :size="15" color="var(--accent)" />
            <span class="wds-caption-1" style="color:var(--accent); font-weight:600">AI에게 질문하기</span>
          </button>
        </div>
      </div>
    </div>

    <div v-else class="center-msg assistive">문제를 불러오지 못했어요. 뒤로 가서 다시 열어 주세요.</div>

    <template #foot>
      <div v-if="itemDone" class="play-foot">
        <WdsButton v-if="!isLast" variant="secondary" @click="router.push('/notes')">그만하기</WdsButton>
        <WdsButton block @click="nextItem">{{ isLast ? '오답 노트로' : '다음' }}</WdsButton>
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
          다음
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
.play-badge--type { background: var(--blue-99); color: var(--accent); }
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
.chat-btn-row { display: flex; flex-wrap: wrap; gap: 8px; }
.play-foot { display: flex; gap: 10px; }

@media (max-width: 760px) {
  .count { font-size: 12px; white-space: nowrap; }
  .feedback-banner { flex-wrap: wrap; }
  .chat-btn { min-height: 44px; }
}
</style>