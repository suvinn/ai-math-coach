<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useToast } from '@/composables/useToast'
import AppShell from '@/components/common/AppShell.vue'
import MistakeExample from '@/components/quiz/MistakeExample.vue'
import GoalPlanner from '@/components/teacher/GoalPlanner.vue'
import MistakeTypePicker from '@/components/teacher/MistakeTypePicker.vue'
import SubtypeList from '@/components/teacher/SubtypeList.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import WdsIcon from '@/components/common/WdsIcon.vue'
import { chapterName } from '@/utils/chapter'
import { isoDay, shortDate } from '@/utils/date'
import { goalPlan, newSubtypes } from '@/utils/homework'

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

// ── 진도 목표 ──
const planning = ref(false)
const plan = computed(() => goalPlan(student.value.goals, student.value.units, student.value.homeworks))
const supports = computed(() => student.value.suggestions.filter((s) => s.ready).reduce((sum, s) => sum + s.count, 0))

/** 목표마다 마치기까지 남은 것. 모든 유형을 풀고 보충과 확인도 끝나면 마칠 수 있다. */
function goalLeft(g) {
  const unit = student.value.units.find((u) => u.chapter_major === g.chapter_major && u.chapter_middle === g.chapter_middle)
  if (!unit) return '앱에 없는 단원이에요'
  const count = (test) => unit.subtypes.filter(test).length
  const unsolved = count((s) => s.given && !s.solved)
  const extra = count((s) => ['support', 'check'].includes(s.state))
  return [
    newSubtypes(unit).length && `안 낸 유형 ${newSubtypes(unit).length}개`,
    unsolved && `안 푼 유형 ${unsolved}개`,
    extra && `보충·확인할 유형 ${extra}개`,
  ].filter(Boolean).join(', ')
}

async function saveGoals(rows) {
  if (await save(api.post(`/teacher/students/${student.value.id}/goals`, rows))) planning.value = false
}

// ── 숙제 ──
function homeworkText(h) {
  if (!h.completed_at) return h.answered ? `${h.answered}문제까지 풀었어요` : '아직 시작하지 않았어요'
  return `${shortDate(h.completed_at)}에 제출`
}
/** 제출한 숙제에서 틀린 문제를 다시 맞혔는지. 어느 숙제를 열어 봐야 하는지 알려 준다. */
function leftText(h) {
  const wrong = h.total - h.score
  if (!wrong) return '다 맞힘'
  return h.left ? `틀린 ${wrong}문제 중 ${h.left}문제 남음` : `틀린 ${wrong}문제를 다시 맞힘`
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
      <WdsButton block class="give" @click="router.push(`/teacher/students/${student.id}/homework`)">숙제 내기</WdsButton>
      <p v-if="student.push !== null" class="push">숙제 알림: {{ student.push ? '켜짐' : '꺼짐' }}</p>

      <section class="list-section">
        <h2 class="section-title">보충할 유형</h2>
        <p v-if="!student.suggestions.length" class="none">지금은 없어요. 틀린 유형이 생기면 여기에 나와요.</p>
        <ul v-else class="list">
          <li v-for="s in student.suggestions" :key="s.chapter_middle + s.problem_subtype" class="list-row suggestion">
            <span class="list-main">
              <span class="list-title">{{ s.problem_subtype }}</span>
              <span class="list-sub">
                {{ chapterName(s.chapter_middle) }} ·
                <template v-if="s.purpose === 'check' && !s.ready">{{ shortDate(s.ready_on) }}부터 확인</template>
                <template v-else-if="s.wrong">{{ s.total }}문제 중 {{ s.wrong }}문제 틀림</template>
                <template v-else>시험에서 틀린 뒤 보충 {{ s.total }}문제 맞힘</template>
              </span>
              <span v-if="!s.count" class="list-sub">이 유형은 새 문제를 다 썼어요. 수업에서 직접 봐 주세요.</span>
              <span v-else-if="s.unchecked" class="list-sub">왜 틀렸는지 골라 주세요. 실수면 보충만 하고, 개념이면 5일 뒤에 한 번 더 확인해요.</span>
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
      </section>

      <section class="list-section">
        <h2 class="section-title">숙제</h2>
        <p v-if="!student.homeworks.length" class="none">아직 낸 숙제가 없어요.</p>
        <ul v-else class="list">
          <li v-for="h in student.homeworks" :key="h.id">
            <router-link class="list-row" :to="`/teacher/homework/${h.id}`">
              <span class="list-main">
                <span class="list-title">{{ shortDate(h.due_date) }}까지 {{ h.total }}문제</span>
                <span class="list-sub">{{ homeworkText(h) }}</span>
                <span v-if="h.completed_at" class="left" :data-on="h.left > 0">{{ leftText(h) }}</span>
              </span>
              <WdsIcon name="chevron-right" :size="18" color="var(--label-assistive)" />
            </router-link>
          </li>
        </ul>
      </section>

      <section class="list-section">
        <h2 class="section-title">진도 목표</h2>
        <p v-if="plan" class="pace">
          다음 숙제에 <b>새 유형 {{ plan.need }}개</b><template v-if="supports">와 <b>보충 {{ supports }}문제</b></template>를 내면 돼요.
          <template v-if="plan.late.length"><br /><span class="late">{{ plan.late.map((g) => chapterName(g.chapter_middle)).join(', ') }}: 날짜에 맞추려면 이미 다 냈어야 해요. 밀린 유형까지 넣은 수예요.</span></template>
          <template v-if="plan.last.times"><br />{{ shortDate(plan.last.due_date) }}까지 숙제를 {{ plan.last.times }}번 낼 수 있어요.</template>
        </p>
        <p v-else-if="!student.goals.length" class="none">끝낼 날짜를 정하면 소단원마다 마칠 날짜를 화·토 숙제에 맞춰 나누고, 숙제 내기에 유형 수를 미리 넣어 둬요.</p>
        <ul v-if="student.goals.length" class="list">
          <li v-for="g in student.goals" :key="g.id" class="list-row goal">
            <span class="list-main">
              <span class="list-title">{{ chapterName(g.chapter_middle) }}</span>
              <span class="list-sub">{{ g.finished_on ? `${shortDate(g.finished_on)}에 마침` : `${shortDate(g.due_date)}까지` }}<template v-if="!g.finished_on && goalLeft(g)"> · {{ goalLeft(g) }}</template></span>
              <span v-if="!g.finished_on && !goalLeft(g)" class="left">모두 풀고 보충도 끝났어요. 마칠 수 있어요.</span>
            </span>
            <button class="text-btn" @click="save(api.patch(`/teacher/goals/${g.id}`, { finished: !g.finished_on }))">
              {{ g.finished_on ? '마침 취소' : '마쳤어요' }}
            </button>
            <button v-if="!g.finished_on" class="text-btn text-btn--quiet" @click="save(api.delete(`/teacher/goals/${g.id}`))">지우기</button>
          </li>
        </ul>
        <button v-if="student.goals.length" class="text-btn" :aria-expanded="planning" @click="planning = !planning">{{ planning ? '접기' : '날짜 다시 나누기' }}</button>
        <GoalPlanner v-if="planning || !student.goals.length" :student="student" @save="saveGoals" />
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

      <section class="list-section">
        <h2 class="section-title">유형별 기록</h2>
        <SubtypeList v-for="u in student.units" :key="u.chapter_middle" :unit="u" />
      </section>
    </template>
  </AppShell>
</template>

<style scoped>
.push { margin: 10px 0 0; font: var(--weight-regular) 14px/1.6 var(--font-sans); color: var(--label-alternative); }
.back-link { display: inline-block; padding: 8px 0; font: var(--weight-medium) 14px/1.4 var(--font-sans); color: var(--label-assistive); }
.none { margin: 0; font: var(--weight-regular) 14px/1.6 var(--font-sans); color: var(--label-assistive); }
.give { margin-bottom: 28px; }
.left { font: var(--weight-semibold) 14px/1.5 var(--font-sans); color: var(--status-positive); }
.left[data-on='true'] { color: var(--status-negative); }
.pace { margin: 0 0 12px; font: var(--weight-regular) 15px/1.6 var(--font-sans); }
.pace b { font-weight: var(--weight-semibold); }
.suggestion { align-items: flex-start; }
.late { color: var(--status-negative); }
.goal { gap: 8px; }
.form { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 8px; margin-top: 12px; }
.form > :last-child { grid-column: 1 / -1; }
</style>
