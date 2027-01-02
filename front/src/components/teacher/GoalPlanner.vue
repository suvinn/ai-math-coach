<script setup>
// 진도 목표 정하기: 범위와 끝낼 날짜를 고르면 소단원마다 마칠 날짜를 수업일에 나눠 준다.
import { computed, ref, watch } from 'vue'
import WdsButton from '@/components/common/WdsButton.vue'
import { chapterName } from '@/utils/chapter'
import { isoDay, shortDate } from '@/utils/date'
import { CLASS_DAY_NAMES, MAX_COUNT, goalPlan, homeworkDays, newSubtypes, spreadGoals } from '@/utils/homework'

const props = defineProps({ student: { type: Object, required: true } })
const emit = defineEmits(['save'])

const goalOf = (u) => props.student.goals.find((g) => g.chapter_major === u.chapter_major && g.chapter_middle === u.chapter_middle)
const units = props.student.units.filter((u) => newSubtypes(u).length && !goalOf(u)?.finished_on)

// 이미 정한 목표가 있으면 그 범위와 마지막 날짜에서 시작한다.
const planned = units.filter(goalOf)
const from = ref(planned.length ? units.indexOf(planned[0]) : 0)
const to = ref(planned.length ? units.indexOf(planned.at(-1)) : units.length - 1)
const until = ref([...planned.map((u) => goalOf(u).due_date), isoDay(planned.length ? 1 : 28)].sort().at(-1))

const rows = ref([])
watch([from, to, until], () => {
  if (to.value < from.value) to.value = from.value
  rows.value = until.value ? spreadGoals(units.slice(from.value, to.value + 1), until.value, props.student.homeworks) : []
}, { immediate: true })

const times = computed(() => homeworkDays(until.value, props.student.homeworks).length)
const need = computed(() => goalPlan(rows.value, units, props.student.homeworks)?.need)
</script>

<template>
  <p v-if="!units.length" class="none">목표를 정할 소단원이 없어요. 앱에 있는 유형을 모두 한 번씩 냈어요.</p>
  <div v-else class="planner">
    <label>어디부터
      <select v-model="from" class="input">
        <option v-for="(u, i) in units" :key="i" :value="i">{{ chapterName(u.chapter_middle) }}</option>
      </select>
    </label>
    <label>어디까지
      <select v-model="to" class="input">
        <option v-for="(u, i) in units" :key="i" :value="i" :disabled="i < from">{{ chapterName(u.chapter_middle) }}</option>
      </select>
    </label>
    <label class="wide">언제까지
      <input v-model="until" class="input" type="date" />
    </label>

    <p v-if="!rows.length" class="wide none">그 날짜까지 풀어 올 숙제를 낼 수업일이 없어요. 더 뒤로 골라 주세요.</p>
    <template v-else>
      <p class="wide pace">{{ CLASS_DAY_NAMES }} 숙제 <b>{{ times }}번</b>에 나눴어요. 다음 숙제에는 새 유형을 <b>{{ need }}개</b> 내면 돼요.</p>
      <ul class="wide rows">
        <li v-for="r in rows" :key="r.chapter_major + r.chapter_middle">
          <span>{{ chapterName(r.chapter_middle) }}<small>{{ r.due_date ? shortDate(r.due_date) : '날짜를 골라 주세요' }} · 안 낸 유형 {{ newSubtypes(r.unit).length }}개</small></span>
          <input v-model="r.due_date" class="input" type="date" :aria-label="`${chapterName(r.chapter_middle)} 마칠 날짜`" />
        </li>
      </ul>
      <p v-if="need > MAX_COUNT" class="wide pace">한 숙제에는 {{ MAX_COUNT }}문제까지 낼 수 있어요. 날짜를 더 뒤로 골라 주세요.</p>
      <WdsButton class="wide" variant="secondary" :disabled="need > MAX_COUNT || rows.some((r) => !r.due_date)" @click="emit('save', rows.map(({ unit, ...row }) => row))">이 날짜로 정하기</WdsButton>
    </template>
  </div>
</template>

<style scoped>
.planner { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px 8px; margin-top: 12px; }
.planner label { display: flex; flex-direction: column; gap: 4px; min-width: 0; font: var(--weight-medium) 13px/1.5 var(--font-sans); color: var(--label-alternative); }
.wide { grid-column: 1 / -1; }
.none, .pace { margin: 0; font: var(--weight-regular) 14px/1.6 var(--font-sans); word-break: keep-all; }
.none { color: var(--label-assistive); }
.pace b { font-weight: var(--weight-semibold); }
.rows { margin: 0; padding: 0; list-style: none; border-bottom: 1px solid var(--line-normal-normal); }
.rows li { display: flex; align-items: center; gap: 8px; padding: 8px 0; border-top: 1px solid var(--line-normal-normal); font: var(--weight-medium) 15px/1.4 var(--font-sans); }
.rows span { flex: 1; min-width: 0; display: flex; flex-direction: column; word-break: keep-all; }
.rows small { font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-assistive); }
.rows .input { flex: none; width: 150px; }
</style>
