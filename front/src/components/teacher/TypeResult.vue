<script setup>
// 숙제에 나온 유형 하나: 이번에 틀린 수, 지금까지의 기록, 다시 푼 결과. 누르면 문제가 펼쳐진다.
import { computed } from 'vue'
import InlineTex from '@/components/common/InlineTex.vue'
import ProblemText from '@/components/quiz/ProblemText.vue'
import MistakeTypePicker from './MistakeTypePicker.vue'
import { chapterName } from '@/utils/chapter'
import { shortDate } from '@/utils/date'
import { RETRY_LABEL, retryState } from '@/utils/homework'

const props = defineProps({
  type: { type: Object, required: true },   // utils/homework.js의 groupByType이 만든 것
  done: { type: Boolean, required: true },  // 제출한 숙제인지
  open: { type: Boolean, default: false },
})
defineEmits(['failed'])

const PURPOSE = { progress: '진도', support: '보충', check: '확인' }

const wrong = computed(() => props.type.problems.filter((p) => p.is_correct === false))
const problems = computed(() => [...props.type.problems].sort((a, b) => (a.is_correct ?? 1) - (b.is_correct ?? 1)))

const counts = computed(() => {
  const n = props.type.problems.length
  if (!props.done) return `${n}문제`
  const now = wrong.value.length ? `이번 ${n}문제 중 ${wrong.value.length}문제 틀림` : `${n}문제 맞힘`
  // 이번 숙제가 전부면 같은 말을 두 번 하지 않는다.
  return props.type.total > n && props.type.wrong ? `${now} · 지금까지 ${props.type.total}문제 중 ${props.type.wrong}문제 틀림` : now
})

function retryText({ retry }) {
  if (!retry) return '아직 다시 풀지 않음'
  const when = `(${shortDate(retry.day, false)})`
  return retry.solved ? `다시 ${retry.count}번 풀어 맞힘 ${when}` : `다시 ${retry.count}번 풀었지만 아직 틀림 ${when}`
}

/** 유형 이름 아래에 적는 다시 푼 결과. 틀린 문제가 여럿이면 결과마다 문제 수를 센다. */
const results = computed(() => {
  if (wrong.value.length === 1) return [{ state: retryState(wrong.value[0]), text: retryText(wrong.value[0]) }]
  return Object.keys(RETRY_LABEL)
    .map((state) => ({ state, count: wrong.value.filter((p) => retryState(p) === state).length }))
    .filter((r) => r.count).map((r) => ({ state: r.state, text: `${RETRY_LABEL[r.state]} ${r.count}` }))
})
</script>

<template>
  <details class="type" :open="open">
    <summary>
      <span class="main">
        <span class="name">{{ type.problem_subtype }} <span v-if="type.given" class="tag">보충 숙제 냄</span></span>
        <span class="sub">{{ chapterName(type.chapter_middle) }} · {{ counts }}</span>
        <span v-if="results.length" class="results"><span v-for="r in results" :key="r.state" class="retry" :data-state="r.state">{{ r.text }}</span></span>
      </span>
      <svg class="arrow" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
    </summary>

    <article v-for="p in problems" :key="p.order" class="problem">
      <div class="row">
        <strong>{{ p.order }}번</strong>
        <span v-if="done" class="tag" :data-tone="p.is_correct ? 'done' : 'support'">{{ p.is_correct ? '맞힘' : '틀림' }}</span>
        <span class="sub">{{ PURPOSE[p.purpose] }} · {{ p.difficulty }}</span>
      </div>
      <ProblemText :problem="p" />
      <template v-if="p.is_correct === false">
        <p class="line"><b>고른 답 {{ p.user_answer || '없음' }}</b> <InlineTex :text="p.mistake" /></p>
        <p v-if="wrong.length > 1" class="retry" :data-state="retryState(p)">{{ retryText(p) }}</p>
        <div class="why">
          <span>왜 틀렸나요?</span>
          <MistakeTypePicker :result-id="p.result_id" :value="p.mistake_type" @failed="$emit('failed')" />
        </div>
      </template>
      <details class="answer">
        <summary>정답과 해설</summary>
        <p class="line"><b>정답 <InlineTex :text="p.answer" /></b></p>
        <p class="line"><InlineTex :text="p.explanation" /></p>
      </details>
    </article>
  </details>
</template>

<style scoped>
.type { border-bottom: 1px solid var(--line-normal-normal); }
.type > summary { display: flex; align-items: flex-start; gap: 10px; padding: 14px 0; list-style: none; cursor: pointer; }
.type > summary::-webkit-details-marker { display: none; }
.main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.name { font: var(--weight-semibold) 16px/1.45 var(--font-sans); }
.name .tag { display: inline-block; padding: 2px 6px; vertical-align: 1px; }
.sub { font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-alternative); word-break: keep-all; }
.arrow { flex: none; margin-top: 3px; color: var(--label-assistive); }
.type[open] > summary .arrow { transform: rotate(180deg); }
.results { display: flex; flex-wrap: wrap; gap: 0 12px; }
.retry { margin: 0; font: var(--weight-semibold) 14px/1.5 var(--font-sans); }
.retry[data-state='wrong'] { color: var(--status-negative); }
.retry[data-state='none'] { color: var(--status-cautionary); }
.retry[data-state='solved'] { color: var(--status-positive); }
.problem { display: flex; flex-direction: column; gap: 10px; padding: 4px 0 20px; }
.problem + .problem { padding-top: 20px; border-top: 1px dashed var(--line-normal-normal); }
.line { margin: 0; min-width: 0; overflow-x: auto; overflow-y: hidden; font: var(--weight-regular) 14px/1.8 var(--font-sans); color: var(--label-alternative); white-space: pre-wrap; }
.line b { color: var(--label-normal); }
.why { display: flex; flex-direction: column; gap: 6px; font: var(--weight-semibold) 14px/1.5 var(--font-sans); }
.answer summary { min-height: 32px; cursor: pointer; font: var(--weight-medium) 14px/32px var(--font-sans); color: var(--accent); }
</style>
