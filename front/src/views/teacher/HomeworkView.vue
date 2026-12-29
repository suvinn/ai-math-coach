<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useToast } from '@/composables/useToast'
import FocusShell from '@/components/common/FocusShell.vue'
import InlineTex from '@/components/common/InlineTex.vue'
import ProblemText from '@/components/quiz/ProblemText.vue'
import MistakeTypePicker from '@/components/teacher/MistakeTypePicker.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import { shortDate } from '@/utils/date'

const PURPOSE = { progress: '진도', support: '보충', check: '확인' }

const route = useRoute()
const router = useRouter()
const { toast, showToast } = useToast()

const homework = ref(null)
const confirming = ref(false)

onMounted(async () => {
  try {
    homework.value = unwrap(await api.get(`/teacher/homework/${route.params.id}`))
  } catch {
    showToast('숙제를 불러오지 못했어요', 'negative', 'circle-exclamation')
  }
})

const done = computed(() => !!homework.value?.completed_at)
// 제출한 숙제는 수업에서 볼 틀린 문제를 먼저 보여 준다.
const problems = computed(() => [...homework.value.problems].sort((a, b) => (a.is_correct ?? 1) - (b.is_correct ?? 1)))

function retryText({ count, solved, day }) {
  const when = `(${shortDate(day, false)})`
  return solved ? `다시 ${count}번 풀어 맞힘 ${when}` : `다시 ${count}번 풀었지만 아직 틀림 ${when}`
}

function goBack() {
  router.push(homework.value ? `/teacher/students/${homework.value.student_id}` : '/teacher')
}

async function remove() {
  try {
    await api.delete(`/teacher/homework/${homework.value.id}`)
    goBack()
  } catch (e) {
    showToast(e?.response?.data?.message || '지우지 못했어요', 'negative', 'circle-exclamation')
  }
}
</script>

<template>
  <FocusShell title="숙제" :toast="toast" @back="goBack">
    <template v-if="homework">
      <h1 class="page-title">{{ homework.student_name }} · {{ shortDate(homework.due_date) }}까지</h1>
      <p class="summary">
        {{ done ? `${homework.total}문제 중 ${homework.score}문제를 맞혔어요. 틀린 문제부터 보여요.` : homework.answered ? `${homework.total}문제를 냈고 ${homework.answered}문제까지 풀었어요.` : `${homework.total}문제를 냈고 아직 시작하지 않았어요.` }}
      </p>

      <article v-for="p in problems" :key="p.order" class="problem">
        <div class="row">
          <strong>{{ p.order }}번</strong>
          <span class="tag" :data-tone="p.purpose">{{ PURPOSE[p.purpose] }}</span>
          <span v-if="done" class="tag" :data-tone="p.is_correct ? 'done' : 'support'">{{ p.is_correct ? '맞힘' : '틀림' }}</span>
          <span class="subtype">{{ p.problem_subtype }} · {{ p.difficulty }}</span>
        </div>
        <ProblemText :problem="p" />
        <p v-if="done && !p.is_correct" class="line"><b>고른 답 {{ p.user_answer || '없음' }}</b> <InlineTex :text="p.mistake" /></p>
        <p v-if="done && !p.is_correct" class="line retry" :data-state="p.retry ? (p.retry.solved ? 'done' : 'wrong') : null">
          {{ p.retry ? retryText(p.retry) : '아직 다시 풀지 않음' }}
        </p>
        <div v-if="p.result_id && !p.is_correct" class="why">
          <span>왜 틀렸나요?</span>
          <MistakeTypePicker
            :result-id="p.result_id" :value="p.mistake_type"
            @failed="showToast('저장하지 못했어요', 'negative', 'circle-exclamation')"
          />
        </div>
        <details>
          <summary>정답과 해설</summary>
          <p class="line"><b>정답 <InlineTex :text="p.answer" /></b></p>
          <p class="line"><InlineTex :text="p.explanation" /></p>
        </details>
      </article>

      <div v-if="!done" class="remove">
        <button v-if="!confirming" class="text-btn text-btn--quiet" @click="confirming = true">숙제 취소하기</button>
        <template v-else>
          <p class="line">학생이 풀던 답도 함께 사라져요. 취소할까요?</p>
          <div class="foot-row">
            <WdsButton variant="secondary" @click="confirming = false">그대로 두기</WdsButton>
            <WdsButton variant="secondary" @click="remove">숙제 취소</WdsButton>
          </div>
        </template>
      </div>
    </template>
  </FocusShell>
</template>

<style scoped>
.page-title { margin-bottom: 6px; }
.summary { margin: 0 0 8px; font: var(--weight-regular) 15px/1.6 var(--font-sans); color: var(--label-alternative); }
.problem { display: flex; flex-direction: column; gap: 10px; padding: 20px 0; border-bottom: 1px solid var(--line-normal-normal); }
.problem .row { flex-wrap: wrap; }
.subtype { font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-assistive); }
.line { margin: 0; min-width: 0; overflow-x: auto; overflow-y: hidden; font: var(--weight-regular) 14px/1.8 var(--font-sans); color: var(--label-alternative); white-space: pre-wrap; }
.line b { color: var(--label-normal); }
/* 오답 노트에서 다시 푼 기록 */
.retry { font-weight: var(--weight-semibold); }
.retry[data-state='done'] { color: var(--status-positive); }
.retry[data-state='wrong'] { color: var(--status-negative); }
summary { min-height: 32px; cursor: pointer; font: var(--weight-medium) 14px/32px var(--font-sans); color: var(--accent); }
.why { display: flex; flex-direction: column; gap: 6px; font: var(--weight-semibold) 14px/1.5 var(--font-sans); }
.remove { padding: 24px 0; display: flex; flex-direction: column; gap: 12px; align-items: flex-start; }
</style>
