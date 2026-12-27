<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useToast } from '@/composables/useToast'
import AppShell from '@/components/common/AppShell.vue'
import MistakeExample from '@/components/quiz/MistakeExample.vue'
import MistakeTypePicker from '@/components/teacher/MistakeTypePicker.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import WdsIcon from '@/components/common/WdsIcon.vue'
import { chapterName } from '@/utils/chapter'
import { isoDay, shortDate } from '@/utils/date'

const route = useRoute()
const router = useRouter()
const { toast, showToast } = useToast()

const student = ref(null)
const failed = ref(false)

async function load() {
  try {
    student.value = unwrap(await api.get(`/teacher/students/${route.params.id}`))
  } catch {
    failed.value = true
  }
}
onMounted(load)

/** 저장하고 화면을 새로 불러온다. 실패하면 서버가 알려 준 이유를 보여 준다. */
async function save(request) {
  try {
    const data = unwrap(await request)
    await load()
    return data
  } catch (e) {
    showToast(e?.response?.data?.message || '저장하지 못했어요', 'negative', 'circle-exclamation')
  }
}

// ── 유형 현황 ──
const STATE = { support: '보충 필요', check: '확인 필요', done: '보충 끝' }

function subtypeText(t) {
  if (!t.given) return '아직 안 냈어요'
  if (!t.solved) return `${t.given}문제를 냈어요`
  return `${t.solved}문제 풀고 ${t.wrong}문제 틀림 · 새 문제 ${t.total - t.given}개 남음`
}

// ── 진도 목표 ──
const goalUnit = ref('')
const goalDate = ref(isoDay(14))
const unitsWithoutGoal = computed(() => student.value.units.filter(
  (u) => !student.value.goals.some((g) => g.chapter_middle === u.chapter_middle && g.chapter_major === u.chapter_major)
))
const month = new Date().getMonth() + 1
const monthGoals = computed(() => student.value.goals.filter((g) => g.due_date.slice(0, 7) === isoDay().slice(0, 7)))

async function addGoal() {
  const u = unitsWithoutGoal.value[goalUnit.value]
  if (!u || !goalDate.value) return showToast('단원과 날짜를 골라 주세요', 'negative', 'circle-exclamation')
  await save(api.post(`/teacher/students/${student.value.id}/goals`, {
    chapter_major: u.chapter_major, chapter_middle: u.chapter_middle, due_date: goalDate.value,
  }))
  goalUnit.value = ''
}

// ── 보고서 ──
const reportStart = ref(isoDay(-13))
const reportEnd = ref(isoDay())

async function makeReport() {
  const made = await save(api.post(`/teacher/students/${student.value.id}/reports`, {
    start_date: reportStart.value, end_date: reportEnd.value,
  }))
  if (made) router.push(`/teacher/reports/${made.id}`)
}
</script>

<template>
  <AppShell :tabs="false" :toast="toast">
    <p v-if="failed" class="page-empty">학생 기록을 불러오지 못했어요. 잠시 뒤에 다시 열어 주세요.</p>
    <p v-else-if="!student" class="page-empty">기록을 불러오는 중…</p>

    <template v-else>
      <router-link to="/teacher" class="back-link">학생 목록</router-link>
      <h1 class="page-title">{{ student.name }}</h1>

      <section class="list-section">
        <h2 class="section-title">보충할 유형</h2>
        <p v-if="!student.suggestions.length" class="none">지금은 없어요. 틀린 유형이 생기면 여기에 나와요.</p>
        <ul v-else class="list">
          <li v-for="s in student.suggestions" :key="s.chapter_middle + s.problem_subtype" class="list-row suggestion">
            <span class="list-main">
              <span class="list-title">{{ s.problem_subtype }}</span>
              <span class="list-sub">
                {{ chapterName(s.chapter_middle) }} ·
                {{ s.purpose === 'check' && !s.ready ? `${shortDate(s.ready_on)}부터 확인` : `${s.total}문제 중 ${s.wrong}문제 틀림` }}
              </span>
              <span v-if="!s.count" class="list-sub">이 유형은 새 문제를 다 썼어요. 수업에서 직접 봐 주세요.</span>
              <span v-else-if="s.unchecked && s.purpose === 'support'" class="list-sub">왜 틀렸는지 고르면 보충할 문제 수가 맞춰져요.</span>
              <template v-for="m in s.mistakes" :key="m.result_id">
                <MistakeExample :mistake="m" />
                <MistakeTypePicker
                  :result-id="m.result_id" :value="m.mistake_type" @saved="load"
                  @failed="showToast('저장하지 못했어요', 'negative', 'circle-exclamation')"
                />
              </template>
            </span>
            <span class="tag" :data-tone="s.purpose">{{ s.purpose === 'support' ? '보충 필요' : '확인 필요' }}</span>
          </li>
        </ul>
        <WdsButton block class="gap" @click="router.push(`/teacher/students/${student.id}/homework`)">숙제 내기</WdsButton>
      </section>

      <section class="list-section">
        <h2 class="section-title">숙제</h2>
        <p v-if="!student.homeworks.length" class="none">아직 낸 숙제가 없어요.</p>
        <ul v-else class="list">
          <li v-for="h in student.homeworks" :key="h.id">
            <router-link class="list-row" :to="`/teacher/homework/${h.id}`">
              <span class="list-main">
                <span class="list-title">{{ shortDate(h.due_date) }}까지 {{ h.total }}문제</span>
                <span class="list-sub">
                  {{ h.completed_at ? `${shortDate(h.completed_at)}에 제출 · ${h.score}문제 맞힘` : h.answered ? `${h.answered}문제까지 풀었어요` : '아직 시작하지 않았어요' }}
                </span>
              </span>
              <WdsIcon name="chevron-right" :size="18" color="var(--label-assistive)" />
            </router-link>
          </li>
        </ul>
      </section>

      <section class="list-section">
        <h2 class="section-title">유형 현황</h2>
        <details v-for="u in student.units" :key="u.chapter_middle" class="unit">
          <summary>
            {{ chapterName(u.chapter_middle) }}
            <span>{{ u.subtypes.length }}유형 중 {{ u.subtypes.filter((t) => t.solved).length }}유형 풀었어요</span>
          </summary>
          <ul>
            <li v-for="t in u.subtypes" :key="t.problem_subtype">
              <span class="list-main">
                <span>{{ t.problem_subtype }}</span>
                <span class="list-sub">{{ subtypeText(t) }}</span>
              </span>
              <span v-if="STATE[t.state]" class="tag" :data-tone="t.state">{{ STATE[t.state] }}</span>
            </li>
          </ul>
        </details>
      </section>

      <section class="list-section">
        <h2 class="section-title">
          진도 목표<template v-if="monthGoals.length"> · {{ month }}월 {{ monthGoals.length }}단원 중 {{ monthGoals.filter((g) => g.finished_on).length }}단원 마침</template>
        </h2>
        <ul v-if="student.goals.length" class="list">
          <li v-for="g in student.goals" :key="g.id" class="list-row goal">
            <span class="list-main">
              <span class="list-title">{{ chapterName(g.chapter_middle) }}</span>
              <span class="list-sub">{{ g.finished_on ? `${shortDate(g.finished_on)}에 마침` : `${shortDate(g.due_date)}까지` }}</span>
            </span>
            <button class="text-btn" @click="save(api.patch(`/teacher/goals/${g.id}`, { finished: !g.finished_on }))">
              {{ g.finished_on ? '마침 취소' : '마쳤어요' }}
            </button>
            <button v-if="!g.finished_on" class="text-btn text-btn--quiet" @click="save(api.delete(`/teacher/goals/${g.id}`))">지우기</button>
          </li>
        </ul>
        <div v-if="unitsWithoutGoal.length" class="form">
          <select v-model="goalUnit" class="input" aria-label="목표 단원">
            <option value="" disabled>단원 고르기</option>
            <option v-for="(u, i) in unitsWithoutGoal" :key="u.chapter_middle" :value="i">{{ chapterName(u.chapter_middle) }}</option>
          </select>
          <input v-model="goalDate" class="input" type="date" aria-label="마칠 날짜" />
          <WdsButton variant="secondary" @click="addGoal">목표 넣기</WdsButton>
        </div>
      </section>

      <section class="list-section">
        <h2 class="section-title">보고서</h2>
        <ul v-if="student.reports.length" class="list">
          <li v-for="r in student.reports" :key="r.id">
            <router-link class="list-row" :to="`/teacher/reports/${r.id}`">
              <span class="list-main"><span class="list-title">{{ shortDate(r.start_date, false) }} ~ {{ shortDate(r.end_date, false) }}</span></span>
              <WdsIcon name="chevron-right" :size="18" color="var(--label-assistive)" />
            </router-link>
          </li>
        </ul>
        <div class="form">
          <input v-model="reportStart" class="input" type="date" aria-label="보고서 시작 날짜" />
          <input v-model="reportEnd" class="input" type="date" aria-label="보고서 끝 날짜" />
          <WdsButton variant="secondary" @click="makeReport">보고서 만들기</WdsButton>
        </div>
      </section>
    </template>
  </AppShell>
</template>

<style scoped>
.back-link { display: inline-block; padding: 8px 0; font: var(--weight-medium) 14px/1.4 var(--font-sans); color: var(--label-assistive); }
.none { margin: 0; font: var(--weight-regular) 14px/1.6 var(--font-sans); color: var(--label-assistive); }
.gap { margin-top: 12px; }
.suggestion { align-items: flex-start; }
.goal { gap: 8px; }
.unit { margin-bottom: 8px; border: 1px solid var(--line-normal-normal); border-radius: 14px; }
.unit summary { padding: 14px 16px; cursor: pointer; font: var(--weight-semibold) 16px/1.5 var(--font-sans); }
.unit summary span { display: block; font: var(--weight-regular) 14px/1.5 var(--font-sans); color: var(--label-alternative); }
.unit ul { margin: 0; padding: 0 16px 6px; list-style: none; }
.unit li { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-top: 1px solid var(--line-normal-normal); font: var(--weight-medium) 15px/1.5 var(--font-sans); }
.form { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 8px; margin-top: 12px; }
.form > :last-child { grid-column: 1 / -1; }
</style>
