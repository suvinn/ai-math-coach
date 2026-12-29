<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useToast } from '@/composables/useToast'
import Logo from '@/components/common/Logo.vue'
import MistakeExample from '@/components/quiz/MistakeExample.vue'
import ProblemText from '@/components/quiz/ProblemText.vue'
import Toast from '@/components/common/Toast.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import { chapterName } from '@/utils/chapter'
import { shortDate } from '@/utils/date'
import { MISTAKE_TYPES } from '@/utils/mistake'

const NEXT = { support: '보충을 더 해요', check: '다음 주에 한 번 더 확인해요', done: '보충을 마쳤어요', ok: '보충을 마쳤어요' }

const route = useRoute()
const router = useRouter()
const { toast, showToast } = useToast()

const report = ref(null)
const saving = ref(false)
const pageTitle = document.title

onMounted(async () => {
  try {
    report.value = unwrap(await api.get(`/teacher/reports/${route.params.id}`))
    // PDF로 저장할 때 파일 이름이 된다.
    document.title = `학습 보고 ${report.value.student_name} ${report.value.end_date}`
  } catch {
    showToast('보고서를 불러오지 못했어요', 'negative', 'circle-exclamation')
  }
})
onUnmounted(() => { document.title = pageTitle })

const concept  = computed(() => report.value.weak.filter((w) => !w.careless))
const careless = computed(() => report.value.weak.filter((w) => w.careless))
// '개념을 모름 1문제, 계산 실수 1문제'
const causeText = (causes) => MISTAKE_TYPES.filter((t) => causes[t.value]).map((t) => `${t.label} ${causes[t.value]}문제`).join(', ')

async function save() {
  const { comment, next_plan } = report.value
  await api.patch(`/teacher/reports/${report.value.id}`, { comment, next_plan })
}

async function saveAsPdf() {
  saving.value = true
  try {
    await save()
    await nextTick()
    window.print()
  } catch {
    showToast('의견을 저장하지 못했어요', 'negative', 'circle-exclamation')
  } finally {
    saving.value = false
  }
}

async function goBack() {
  try { await save() } catch { return showToast('의견을 저장하지 못했어요', 'negative', 'circle-exclamation') }
  router.push(`/teacher/students/${report.value.student_id}`)
}
</script>

<template>
  <div class="report-page">
    <header class="bar">
      <button class="text-btn" :disabled="!report" @click="goBack">저장하고 돌아가기</button>
      <WdsButton size="medium" :disabled="!report || saving" @click="saveAsPdf">PDF로 저장</WdsButton>
    </header>

    <main v-if="report" class="paper">
      <div class="head">
        <div>
          <h1>학습 보고</h1>
          <p>{{ report.student_name }}</p>
          <p>{{ shortDate(report.start_date, false) }} ~ {{ shortDate(report.end_date, false) }}</p>
        </div>
        <Logo :size="22" />
      </div>

      <section>
        <h2>진도</h2>
        <ul>
          <li v-if="report.goal_total">{{ report.goal_month }}월 목표 {{ report.goal_total }}단원 중 {{ report.goal_done }}단원을 마쳤어요.</li>
          <li v-if="report.finished.length">이번에 마친 단원: {{ report.finished.map(chapterName).join(', ') }}</li>
          <li v-for="u in report.units" :key="u.chapter_middle">{{ chapterName(u.chapter_middle) }}: 새 문제 {{ u.total }}개 중 {{ u.correct }}개를 맞혔어요.</li>
          <li v-if="report.homework_total">숙제 {{ report.homework_total }}번 중 {{ report.homework_done }}번을 냈어요.</li>
          <li v-if="!report.units.length">이 기간에 푼 새 문제가 없어요.</li>
        </ul>
      </section>

      <section>
        <h2>취약한 유형과 보충</h2>
        <p v-if="!concept.length">이 기간에는 {{ careless.length ? '개념을 다시 볼' : '보충이 필요한' }} 유형이 없었어요.</p>
        <div v-for="w in concept" :key="w.chapter_middle + w.problem_subtype" class="weak">
          <div class="weak-head">
            <strong>{{ w.problem_subtype }}</strong>
            <span>{{ chapterName(w.chapter_middle) }}</span>
          </div>
          <dl>
            <dt>왜 취약한가</dt>
            <dd>
              {{ w.total ? `${w.total}문제 중 ${w.wrong}문제를 틀렸어요.` : '단원 시험에서 틀린 유형이에요.' }}
              <template v-if="causeText(w.causes)">({{ causeText(w.causes) }})</template>
              <MistakeExample v-for="(m, i) in w.mistakes" :key="i" :mistake="m" />
            </dd>
            <dt>보충</dt>
            <dd>
              <template v-if="w.extra_total">
                새 문제 {{ w.extra_total }}개 중 {{ w.extra_correct }}개를 맞혔어요. <b>{{ NEXT[w.state] }}.</b>
              </template>
              <b v-else>새 문제로 보충해요.</b>
            </dd>
          </dl>
        </div>
      </section>

      <section v-if="careless.length">
        <h2>실수로 틀린 유형</h2>
        <ul>
          <li v-for="w in careless" :key="w.chapter_middle + w.problem_subtype">
            <strong>{{ w.problem_subtype }}</strong>: {{ causeText(w.causes) }}.
            <template v-if="w.extra_total">새 문제 {{ w.extra_total }}개 중 {{ w.extra_correct }}개를 맞혔어요. {{ NEXT[w.state] }}.</template>
            <template v-else>새 문제로 보충해요.</template>
          </li>
        </ul>
      </section>

      <section>
        <h2>선생님 의견</h2>
        <textarea v-model="report.comment" class="input" rows="3" maxlength="2000" placeholder="수업에서 본 모습을 적어 주세요" aria-label="선생님 의견" />
        <p class="written">{{ report.comment }}</p>
      </section>

      <section>
        <h2>다음 2주</h2>
        <textarea v-model="report.next_plan" class="input" rows="3" maxlength="2000" placeholder="다음에 나갈 진도와 보충 계획을 적어 주세요" aria-label="다음 2주 계획" />
        <p class="written">{{ report.next_plan }}</p>
      </section>

      <section v-if="report.sheet.length" class="sheet">
        <h2>보충 문제</h2>
        <p class="meta">풀이를 쓴 다음 앱의 숙제에 답을 넣어 주세요.</p>
        <article v-for="(p, i) in report.sheet" :key="i">
          <p class="meta">{{ i + 1 }}. {{ p.problem_subtype }}</p>
          <ProblemText :problem="p" />
          <div class="work">풀이</div>
        </article>
      </section>
    </main>
    <Toast :toast="toast" />
  </div>
</template>

<style scoped>
.report-page { min-height: 100vh; background: var(--background-normal-alternative); word-break: keep-all; }
.bar {
  position: sticky; top: 0; z-index: 30; padding: 8px 16px;
  display: flex; align-items: center; justify-content: space-between;
  background: var(--background-normal-normal); border-bottom: 1px solid var(--line-normal-normal);
}
.paper { max-width: 720px; margin: 0 auto; padding: 28px 20px 48px; background: var(--background-normal-normal); font: var(--weight-regular) 15px/1.7 var(--font-sans); }
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding-bottom: 14px; border-bottom: 2px solid var(--label-normal); }
h1 { margin: 0; font: var(--weight-bold) 24px/1.4 var(--font-sans); }
.head p { margin: 0; color: var(--label-alternative); }
section { margin-top: 22px; break-inside: avoid-page; }
.sheet { break-inside: auto; }
h2 { margin: 0 0 8px; font: var(--weight-bold) 16px/1.5 var(--font-sans); }
p { margin: 0; }
ul { margin: 0; padding-left: 18px; }
.weak { padding: 14px 0; border-top: 1px solid var(--line-normal-strong); break-inside: avoid; }
.weak-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; }
.weak-head span, .meta { font-size: 13px; color: var(--label-alternative); }
dl { display: grid; grid-template-columns: 88px minmax(0, 1fr); gap: 6px 12px; margin: 8px 0 0; }
dt { color: var(--label-alternative); font-size: 14px; }
dd { margin: 0; }
.written { display: none; white-space: pre-wrap; }
.sheet article { padding: 14px 0; border-top: 1px solid var(--line-normal-normal); break-inside: avoid; }
.work { height: 200px; margin-top: 10px; padding: 8px 10px; border: 1px solid var(--line-normal-strong); border-radius: 8px; font-size: 13px; color: var(--label-assistive); }

@media screen and (max-width: 520px) {
  dl { grid-template-columns: minmax(0, 1fr); gap: 2px; }
  dd + dt { margin-top: 10px; }
}
@media print {
  .bar, textarea { display: none; }
  .report-page { background: none; }
  .paper { max-width: none; padding: 0; font-size: 11pt; }
  .written { display: block; min-height: 1.7em; }
  section { margin-top: 16px; }
  .weak { padding: 9px 0; }
  .head p { display: inline-block; margin-right: 10px; }
  .sheet { break-before: page; margin-top: 0; }
  /* 한 쪽에 두 문제. 그림이 있으면 그만큼 풀이 칸이 줄어든다. */
  .sheet article { display: flex; flex-direction: column; min-height: 122mm; box-sizing: border-box; }
  .work { flex: 1 0 34mm; height: auto; }
}
</style>

<style>
@page { size: A4; margin: 16mm; }
</style>
