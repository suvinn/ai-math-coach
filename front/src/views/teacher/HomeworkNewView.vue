<script setup>
// 숙제 내기: 1단계에서 소단원, 유형, 난이도, 문제 수를 고르고 2단계에서 뽑힌 문제를 읽어 보고 바꾼 뒤 낸다.
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useToast } from '@/composables/useToast'
import FocusShell from '@/components/common/FocusShell.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import CountStepper from '@/components/teacher/CountStepper.vue'
import ProblemCard from '@/components/teacher/ProblemCard.vue'
import SubtypeLine from '@/components/teacher/SubtypeLine.vue'
import { chapterName } from '@/utils/chapter'
import { isoDay, shortDate } from '@/utils/date'
import { LEVELS, MAX_COUNT, currentGoal } from '@/utils/homework'

const route = useRoute()
const router = useRouter()
const { toast, showToast } = useToast()
const path = `/teacher/students/${route.params.id}`

const ready = ref(false)
const busy = ref(false)
const step = ref(1)

const fail = (e, message) => showToast(e?.response?.data?.message || message, 'negative', 'circle-exclamation')

onMounted(async () => {
  try {
    const data = unwrap(await api.get(path))
    extras.value = data.suggestions.filter((s) => s.count).map((s) => ({ ...s, open: false, shown: [], rest: [], picked: [] }))
    units.value = data.units.map((u) => ({ ...u, typed: null, open: false, subtypes: u.subtypes.map((s) => ({ ...s, on: false })) }))
    goal.value = currentGoal(data.goals, units.value)
    if (goal.value) {
      toggleUnit(goal.value.unit)
      goal.value.unit.typed = goal.value.perHomework
    }
    ready.value = true
  } catch (e) {
    fail(e, '학생 기록을 불러오지 못했어요')
  }
})

// ── 1단계: 범위와 난이도 ──
const units = ref([])        // 유형의 on은 고른 유형인지, 소단원의 typed는 직접 정한 문제 수(null이면 고른 유형 수)
const goal = ref(null)       // 지금 맞춰 나갈 진도 목표
const difficulty = ref('auto')

const DIFFICULTY_HINT = {
  auto: '처음 내는 유형은 하부터, 맞힌 유형은 한 단계 어렵게, 틀린 유형은 한 단계 쉽게 내요.',
  하: '유형마다 하 문제가 4개 있어요. 모자라면 가까운 난이도로 채워요.',
  중: '유형마다 중 문제가 4개 있어요. 모자라면 가까운 난이도로 채워요.',
  상: '유형마다 상 문제가 2개뿐이에요. 모자라면 가까운 난이도로 채워요.',
}

const left = (s) => s.total - s.given
const chosen = (u) => u.subtypes.filter((s) => s.on)
const stock = (u) => chosen(u).reduce((sum, s) => sum + left(s), 0)
const countOf = (u) => Math.min(u.typed ?? chosen(u).length, stock(u))
const wanted = computed(() => units.value.reduce((sum, u) => sum + countOf(u), 0))

function unitText(u) {
  const all = u.subtypes.length
  const on = chosen(u).length
  if (on) return on === all ? `${all}유형 모두 고름` : `${all}유형 중 ${on}유형 고름`
  return `${all}유형 중 ${u.subtypes.filter((s) => s.solved).length}유형 풀었어요`
}
function toggleUnit(u) {
  const open = u.subtypes.filter(left)
  const on = !open.every((s) => s.on)
  open.forEach((s) => { s.on = on })
  u.typed = null
}
function setCount(u, n) {
  u.typed = n
  if (n) return
  u.subtypes.forEach((s) => { s.on = false })
  u.typed = null
}

const nextText = computed(() => {
  if (wanted.value > MAX_COUNT) return `한 번에 ${MAX_COUNT}문제까지 낼 수 있어요`
  if (wanted.value) return `${wanted.value}문제 뽑아 보기`
  return extras.value.length ? '보충 문제만 고르기' : '낼 소단원을 골라 주세요'
})

let drawn = ''   // 마지막으로 뽑은 조건. 바뀌지 않았으면 다시 뽑지 않아 고친 것이 남는다
async function next() {
  const body = {
    difficulty: difficulty.value,
    units: units.value.filter(countOf).map((u) => ({
      chapter_major: u.chapter_major, chapter_middle: u.chapter_middle,
      subtypes: chosen(u).map((s) => s.problem_subtype), count: countOf(u),
    })),
  }
  if (JSON.stringify(body) !== drawn) {
    busy.value = true
    try {
      problems.value = body.units.length ? unwrap(await api.post(`${path}/preview`, { ...body, exclude: [...shownIds()] })) : []
      drawn = JSON.stringify(body)
    } catch (e) {
      return fail(e, '문제를 뽑지 못했어요')
    } finally {
      busy.value = false
    }
  }
  step.value = 2
}

// ── 2단계: 뽑힌 문제 ──
const dueDate = ref(isoDay(3))
const problems = ref([])
const pools = {}             // 유형마다 아직 내지 않은 문제. 처음 바꿀 때 불러온다

const progressIds = computed(() => new Set(problems.value.map((p) => p.id)))
const summary = computed(() => LEVELS.map((d) => [d, problems.value.filter((p) => p.difficulty === d).length])
  .filter(([, n]) => n).map(([d, n]) => `${d} ${n}`).join(', '))
const filled = computed(() => difficulty.value === 'auto' ? 0 : problems.value.filter((p) => p.difficulty !== difficulty.value).length)

/** 이 자리의 문제를 같은 유형의 새 문제로 바꾼다. move가 -1이면 더 쉬운 것, 1이면 더 어려운 것 */
async function swap(i, move) {
  const old = problems.value[i]
  const want = LEVELS[LEVELS.indexOf(old.difficulty) + move]
  const key = `${old.chapter_middle}/${old.problem_subtype}`
  busy.value = true
  try {
    pools[key] ??= unwrap(await api.get(`${path}/candidates`, {
      params: { chapter_middle: old.chapter_middle, problem_subtype: old.problem_subtype, purpose: 'progress' },
    }))
  } catch (e) {
    return fail(e, '문제를 불러오지 못했어요')
  } finally {
    busy.value = false
  }
  const pool = pools[key]
  const shown = shownIds()
  const found = pool.find((p) => p.difficulty === want && !progressIds.value.has(p.id) && !shown.has(p.id))
  if (!found) return showToast(`이 유형에는 난이도 ${want}인 새 문제가 더 없어요`, 'negative', 'circle-exclamation')
  problems.value[i] = found
  // 뺀 문제는 맨 뒤로 보내 한 바퀴 돌면 다시 볼 수 있다.
  pool.push(...pool.splice(pool.findIndex((p) => p.id === old.id), 1))
}

// ── 2단계: 보충과 확인 ──
const extras = ref([])       // shown은 읽어 볼 문제, rest는 바꿔 볼 문제, picked는 내기로 한 문제 번호
const pickedCount = computed(() => extras.value.reduce((sum, e) => sum + e.picked.length, 0))

function shownIds() {
  return new Set(extras.value.flatMap((e) => e.shown.map((p) => p.id)))
}
const freeOf = (extra) => extra.rest.filter((p) => !progressIds.value.has(p.id))
function takeFree(extra) {
  return extra.rest.splice(extra.rest.indexOf(freeOf(extra)[0]), 1)[0]
}

async function openExtra(extra) {
  extra.open = !extra.open
  if (!extra.open || extra.shown.length) return
  try {
    const { chapter_middle, problem_subtype, purpose } = extra
    extra.rest = unwrap(await api.get(`${path}/candidates`, { params: { chapter_middle, problem_subtype, purpose } }))
    while (extra.shown.length < extra.count && freeOf(extra).length) extra.shown.push(takeFree(extra))
  } catch (e) {
    extra.open = false
    fail(e, '문제를 불러오지 못했어요')
  }
}
function togglePick(extra, id) {
  extra.picked = extra.picked.includes(id) ? extra.picked.filter((x) => x !== id) : [...extra.picked, id]
}
function swapExtra(extra, i) {
  const [old] = extra.shown.splice(i, 1, takeFree(extra))
  extra.rest.push(old)
  extra.picked = extra.picked.filter((id) => id !== old.id)
}

// ── 내기 ──
const submitText = computed(() => {
  const parts = [problems.value.length && `진도 ${problems.value.length}문제`, pickedCount.value && `보충 ${pickedCount.value}문제`].filter(Boolean)
  return parts.length ? `${parts.join(', ')} 내기` : '낼 문제를 골라 주세요'
})

async function submit() {
  busy.value = true
  try {
    const made = unwrap(await api.post(`${path}/homework`, {
      due_date: dueDate.value,
      progress: problems.value.map((p) => p.id),
      // 화면에 놓인 순서대로 낸다.
      extras: extras.value.filter((e) => e.picked.length).map((e) => ({
        purpose: e.purpose, problem_ids: e.shown.map((p) => p.id).filter((id) => e.picked.includes(id)),
      })),
    }))
    step.value = 0
    router.replace(`/teacher/homework/${made.id}`)
  } catch (e) {
    fail(e, '숙제를 내지 못했어요')
    busy.value = false
  }
}

// 2단계에서 휴대폰의 뒤로 가기를 눌러도 고른 것이 사라지지 않게 1단계로 돌아간다.
onBeforeRouteLeave(() => {
  if (step.value !== 2) return true
  step.value = 1
  return false
})
</script>

<template>
  <FocusShell
    :title="step === 1 ? '숙제 범위 고르기' : '뽑힌 문제 확인'" :toast="toast" :scroll-key="step"
    @back="step === 2 ? (step = 1) : router.push(path)"
  >
    <template v-if="ready && step === 1">
      <h2 class="section-title">소단원과 문제 수 <span class="hint">덜 낸 유형부터 골고루 뽑아요</span></h2>
      <ul class="units block">
        <li v-for="u in units" :key="u.chapter_middle">
          <div class="unit">
            <label class="check">
              <input
                type="checkbox" :checked="chosen(u).length > 0" :disabled="!u.subtypes.some(left)"
                :indeterminate="chosen(u).length > 0 && chosen(u).length < u.subtypes.filter(left).length" @change="toggleUnit(u); $event.target.checked = chosen(u).length > 0"
              />
              {{ chapterName(u.chapter_middle) }}
            </label>
            <CountStepper v-if="chosen(u).length" :model-value="countOf(u)" :max="Math.min(stock(u), MAX_COUNT)" :label="`${chapterName(u.chapter_middle)} 문제 수`" @update:model-value="setCount(u, $event)" />
          </div>
          <button class="text-btn unit-more" :aria-expanded="u.open" @click="u.open = !u.open">
            {{ unitText(u) }}
            · {{ u.open ? '접기' : '유형 보기' }}
          </button>
          <ul v-if="u.open" class="types">
            <li v-for="s in u.subtypes" :key="s.problem_subtype">
              <label class="check check--type">
                <input v-model="s.on" type="checkbox" :disabled="!left(s)" />
                <SubtypeLine :subtype="s" />
              </label>
            </li>
          </ul>
        </li>
      </ul>
      <p v-if="goal" class="note block">
        진도 목표에 맞춰 {{ chapterName(goal.chapter_middle) }} {{ goal.perHomework }}문제를 골라 두었어요. 바꿔도 돼요.
      </p>

      <h2 class="section-title">난이도</h2>
      <div class="levels" role="radiogroup" aria-label="난이도">
        <button v-for="d in ['auto', ...LEVELS]" :key="d" class="pick" role="radio" :aria-checked="difficulty === d" @click="difficulty = d">{{ d === 'auto' ? '자동' : d }}</button>
      </div>
      <p class="note note--below">{{ DIFFICULTY_HINT[difficulty] }}</p>
    </template>

    <template v-if="ready && step !== 1">
      <h2 class="section-title">언제까지</h2>
      <input v-model="dueDate" class="input block" type="date" aria-label="숙제 마감 날짜" />

      <template v-if="extras.length">
        <h2 class="section-title">보충과 확인 <span class="hint">읽어 보고 고른 문제만 나가요</span></h2>
        <div class="extras block">
          <section v-for="e in extras" :key="e.chapter_middle + e.problem_subtype" class="extra">
            <button class="extra-head" :aria-expanded="e.open" @click="openExtra(e)">
              <span class="extra-main">
                {{ e.problem_subtype }}
                <small>
                  {{ e.purpose === 'support' ? '보충' : '확인' }} {{ e.count }}문제쯤이 알맞아요<template v-if="!e.ready"> · {{ shortDate(e.ready_on) }}부터가 좋아요</template>
                </small>
              </span>
              <span class="tag" :data-tone="e.picked.length ? 'done' : e.purpose">{{ e.picked.length ? `${e.picked.length}문제 고름` : e.open ? '접기' : '문제 보기' }}</span>
            </button>
            <div v-if="e.open" class="extra-body">
              <ProblemCard v-for="(p, i) in e.shown" :key="p.id" :problem="p">
                <template #head><p class="card-head"><span class="tag">{{ p.difficulty }}</span></p></template>
                <button class="pick small" :aria-pressed="e.picked.includes(p.id)" @click="togglePick(e, p.id)">
                  {{ e.picked.includes(p.id) ? '낼 문제예요' : '이 문제 내기' }}
                </button>
                <button v-if="freeOf(e).length" class="pick small" @click="swapExtra(e, i)">바꾸기</button>
              </ProblemCard>
              <button v-if="freeOf(e).length" class="text-btn" @click="e.shown.push(takeFree(e))">
                문제 하나 더 보기 (남은 새 문제 {{ freeOf(e).length }}개)
              </button>
            </div>
          </section>
        </div>
      </template>

      <template v-if="problems.length">
        <h2 class="section-title">진도 {{ problems.length }}문제 <span class="hint">{{ summary }}</span></h2>
        <p v-if="filled" class="note">난이도 {{ difficulty }}인 새 문제가 모자라 {{ filled }}문제는 다른 난이도로 채웠어요.</p>
        <template v-for="(p, i) in problems" :key="p.id">
          <h3 v-if="p.chapter_middle !== problems[i - 1]?.chapter_middle" class="chapter">{{ chapterName(p.chapter_middle) }}</h3>
          <ProblemCard :problem="p">
            <template #head>
              <p class="card-head"><b>{{ i + 1 }}</b> {{ p.problem_subtype }} <span class="tag">{{ p.difficulty }}</span></p>
            </template>
            <button class="pick small" :disabled="busy" @click="swap(i, 0)">바꾸기</button>
            <button v-if="p.difficulty !== '하'" class="pick small" :disabled="busy" @click="swap(i, -1)">더 쉽게</button>
            <button v-if="p.difficulty !== '상'" class="pick small" :disabled="busy" @click="swap(i, 1)">더 어렵게</button>
            <button class="text-btn text-btn--quiet out" @click="problems.splice(i, 1)">빼기</button>
          </ProblemCard>
        </template>
      </template>
    </template>

    <template #foot>
      <WdsButton v-if="step === 1" block :disabled="busy || !ready || wanted > MAX_COUNT || !(wanted || extras.length)" @click="next">
        {{ busy ? '뽑는 중…' : nextText }}
      </WdsButton>
      <WdsButton v-else block :disabled="busy || !dueDate || !(problems.length + pickedCount)" @click="submit">{{ submitText }}</WdsButton>
    </template>
  </FocusShell>
</template>

<style scoped>
.block { margin-bottom: 28px; }
.hint { font-weight: var(--weight-regular); color: var(--label-assistive); }
.note { margin: 0 0 12px; font: var(--weight-regular) 14px/1.6 var(--font-sans); color: var(--label-alternative); }
.note.block { margin: -16px 0 28px; }
.note--below { margin-top: 8px; }

.units, .types { margin-top: 0; padding: 0; list-style: none; }
.units { border-bottom: 1px solid var(--line-normal-normal); }
.units > li { padding: 10px 0 6px; border-top: 1px solid var(--line-normal-normal); }
.unit { display: flex; align-items: center; gap: 12px; min-height: 46px; }
.check { flex: 1; min-width: 0; display: flex; align-items: center; gap: 12px; min-height: 44px; font: var(--weight-semibold) 16px/1.4 var(--font-sans); cursor: pointer; }
.check input { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--accent); }
.unit-more { margin-left: 32px; min-height: 36px; padding: 0; font-weight: var(--weight-medium); text-align: left; }
.types { margin-left: 32px; }
.types li { border-top: 1px solid var(--line-normal-normal); }
.check--type { padding: 8px 0; }
.levels { display: grid; grid-template-columns: 1.4fr 1fr 1fr 1fr; gap: 8px; }
.levels .pick { padding: 10px 0; text-align: center; }

.extras { display: flex; flex-direction: column; gap: 8px; }
.extra { border: 1px solid var(--line-normal-normal); border-radius: 12px; }
.extra-head {
  display: flex; align-items: center; gap: 10px; width: 100%; min-height: 48px; padding: 12px 14px;
  border: 0; background: transparent; color: var(--label-normal);
  font: var(--weight-semibold) 15px/1.4 var(--font-sans); text-align: left; cursor: pointer;
}
.extra-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.extra-main small { font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-alternative); }
.extra-body { padding: 0 14px 6px; }

.chapter { margin: 24px 0 10px; font: var(--weight-bold) 17px/1.4 var(--font-sans); }
.card-head { margin: 0 0 6px; font: var(--weight-medium) 14px/1.6 var(--font-sans); color: var(--label-alternative); }
.card-head b { margin-right: 4px; color: var(--accent); }
.card-head .tag { display: inline-block; padding: 2px 7px; }
.small { min-height: 44px; padding: 8px 12px; font-size: 14px; }
.out { margin-left: auto; }
</style>
