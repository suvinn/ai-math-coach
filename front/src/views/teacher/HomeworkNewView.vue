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
import { shortDate } from '@/utils/date'
import { DEFAULT_RATIOS, LEVELS, MAX_COUNT, MISSED_COUNT, goalPlan, loadRatios, nextClassDay, ratioSum, saveRatios } from '@/utils/homework'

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
    units.value = data.units.map((u) => ({ ...u, typed: null, open: false, subtypes: u.subtypes.map((s) => ({ ...s, on: false, missed: false })) }))
    plan.value = goalPlan(data.goals, units.value, data.homeworks)
    plan.value?.picks.forEach(({ unit, count }) => {
      toggleUnit(unit)
      unit.typed = count
    })
    ready.value = true
  } catch (e) {
    fail(e, '학생 기록을 불러오지 못했어요')
  }
})

// ── 1단계: 범위와 난이도 ──
const units = ref([])        // 유형의 on은 고른 유형인지, missed는 종이 시험에서 틀렸는지, 소단원의 typed는 직접 정한 문제 수(null이면 고른 유형 수)
const plan = ref(null)       // 진도 목표에 맞춰 이번에 낼 유형 수
const difficulty = ref('중')
const ratios = ref(loadRatios())   // 난이도를 고르면 하, 중, 상을 섞는 비율
const editing = ref(false)

const ratio = computed(() => ratios.value[difficulty.value])
const sum = computed(() => ratioSum(ratio.value))
const changed = computed(() => LEVELS.some((d) => ratio.value[d] !== DEFAULT_RATIOS[difficulty.value][d]))

function setRatio(level, n) {
  ratio.value[level] = n
  if (LEVELS.every((d) => ratioSum(ratios.value[d]) === 100)) saveRatios(ratios.value)
}
function resetRatio() {
  LEVELS.forEach((d) => setRatio(d, DEFAULT_RATIOS[difficulty.value][d]))
}

const left = (s) => s.total - s.given
const chosen = (u) => u.subtypes.filter((s) => s.on)
const missed = (u) => chosen(u).filter((s) => s.missed)
const least = (s) => (s.missed ? Math.min(MISSED_COUNT, left(s)) : 0)   // 시험에서 틀린 유형은 문제 수가 정해져 있다
const total = (u, count) => chosen(u).reduce((sum, s) => sum + (least(s) || count(s)), 0)
const stock = (u) => total(u, left)
const fixed = (u) => total(u, () => 0)
const countOf = (u) => Math.max(fixed(u), Math.min(u.typed ?? total(u, () => 1), stock(u)))
const wanted = computed(() => units.value.reduce((sum, u) => sum + countOf(u), 0))

function unitText(u) {
  const all = u.subtypes.length
  const on = chosen(u).length
  const tail = missed(u).length ? `, 시험에서 틀린 유형 ${missed(u).length}개` : ''
  if (on) return (on === all ? `${all}유형 모두 고름` : `${all}유형 중 ${on}유형 고름`) + tail
  return `${all}유형 중 ${u.subtypes.filter((s) => s.solved).length}유형 풀었어요`
}
function toggleUnit(u) {
  const open = u.subtypes.filter(left)
  const on = !open.every((s) => s.on)
  open.forEach((s) => { s.on = on; s.missed &&= on })
  u.typed = null
}
function toggleMissed(s) {
  s.missed = !s.missed
  if (s.missed) s.on = true
}
function setCount(u, n) {
  u.typed = n
  if (n) return
  u.subtypes.forEach((s) => { s.on = false; s.missed = false })
  u.typed = null
}

const nextText = computed(() => {
  if (wanted.value > MAX_COUNT) return `한 번에 ${MAX_COUNT}문제까지 낼 수 있어요`
  if (wanted.value && sum.value !== 100) return '난이도 비율의 합을 100%로 맞춰 주세요'
  if (wanted.value) return `${wanted.value}문제 뽑아 보기`
  return extras.value.length ? '보충 문제만 고르기' : '낼 소단원을 골라 주세요'
})

let drawn = ''   // 마지막으로 뽑은 조건. 바뀌지 않았으면 다시 뽑지 않아 고친 것이 남는다
async function next() {
  const body = {
    ratio: ratio.value,
    units: units.value.filter(countOf).map((u) => ({
      chapter_major: u.chapter_major, chapter_middle: u.chapter_middle,
      subtypes: chosen(u).map((s) => s.problem_subtype), missed: missed(u).map((s) => s.problem_subtype), count: countOf(u),
    })),
  }
  if (JSON.stringify(body) !== drawn) {
    busy.value = true
    try {
      const made = body.units.length ? unwrap(await api.post(`${path}/preview`, { ...body, exclude: [...shownIds()] })) : { problems: [] }
      problems.value = made.problems
      short.value = made.problems.length && LEVELS.some((d) => made.wanted[d] !== countLevel(d)) ? levelText((d) => made.wanted[d]) : ''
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
const dueDate = ref(nextClassDay())
const problems = ref([])
const pools = {}             // 유형마다 아직 내지 않은 문제. 처음 바꿀 때 불러온다

const progressIds = computed(() => new Set(problems.value.map((p) => p.id)))
const countLevel = (level) => problems.value.filter((p) => p.difficulty === level).length
const levelText = (count) => LEVELS.filter(count).map((d) => `${d} ${count(d)}`).join(', ')
const short = ref('')        // 새 문제가 모자라 비율대로 뽑지 못했을 때, 비율대로면 몇 문제씩인지
// 시험에서 틀린 유형은 앱에서 틀린 유형처럼 보충으로 낸다. 맞히면 5일 뒤 확인할 유형에 나온다
const drawnMissed = computed(() => problems.value.filter((p) => p.reason === 'missed'))
const REASON = { missed: '시험에서 틀린 유형', new: '안 푼 유형', wrong: '틀린 유형', waiting: '숙제 중인 유형', solved: '푼 유형' }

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
  problems.value[i] = { ...found, reason: old.reason }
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
  const support = pickedCount.value + drawnMissed.value.length
  const progress = problems.value.length - drawnMissed.value.length
  const parts = [progress && `진도 ${progress}문제`, support && `보충 ${support}문제`].filter(Boolean)
  return parts.length ? `${parts.join(', ')} 내기` : '낼 문제를 골라 주세요'
})

async function submit() {
  busy.value = true
  try {
    const made = unwrap(await api.post(`${path}/homework`, {
      due_date: dueDate.value,
      progress: problems.value.filter((p) => p.reason !== 'missed').map((p) => p.id),
      // 화면에 놓인 순서대로 낸다.
      extras: drawnMissed.value.map((p) => ({ purpose: 'support', problem_ids: [p.id] })).concat(extras.value.filter((e) => e.picked.length).map((e) => ({
        purpose: e.purpose, problem_ids: e.shown.map((p) => p.id).filter((id) => e.picked.includes(id)),
      }))),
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
      <h2 class="section-title">소단원과 문제 수 <span class="hint">안 푼 유형, 틀린 유형 순서로 뽑아요</span></h2>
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
            <CountStepper v-if="chosen(u).length" :model-value="countOf(u)" :min="fixed(u)" :max="Math.min(stock(u), MAX_COUNT)" :label="`${chapterName(u.chapter_middle)} 문제 수`" @update:model-value="setCount(u, $event)" />
          </div>
          <button class="text-btn unit-more" :aria-expanded="u.open" @click="u.open = !u.open">
            {{ unitText(u) }}
            · {{ u.open ? '접기' : '유형 보기' }}
          </button>
          <ul v-if="u.open" class="types">
            <li v-for="s in u.subtypes" :key="s.problem_subtype" class="type">
              <label class="check check--type">
                <input v-model="s.on" type="checkbox" :disabled="!left(s)" @change="s.missed &&= s.on" />
                <SubtypeLine :subtype="s" />
              </label>
              <button v-if="left(s)" class="pick small" :aria-pressed="s.missed" :aria-label="`${s.problem_subtype} 시험에서 틀림`" @click="toggleMissed(s)">시험 틀림</button>
            </li>
          </ul>
        </li>
      </ul>
      <p class="note block">
        종이 시험에서 틀린 유형은 '유형 보기'에서 '시험 틀림'을 눌러 주세요. 난이도와 상관없이 하 1문제, 중 1문제가 나가요.
      </p>
      <p v-if="plan" class="note block">
        진도 목표에 맞춰 {{ plan.picks.map((p) => `${chapterName(p.unit.chapter_middle)} ${p.count}문제`).join(', ') }}를 골라 두었어요. 바꿔도 돼요.
      </p>

      <h2 class="section-title">난이도</h2>
      <div class="levels" role="radiogroup" aria-label="난이도">
        <button v-for="d in LEVELS" :key="d" class="pick" role="radio" :aria-checked="difficulty === d" @click="difficulty = d">{{ d }}</button>
      </div>
      <div class="mix">
        <span>{{ LEVELS.map((d) => `${d} ${ratio[d]}%`).join(' · ') }}</span>
        <button class="text-btn" :aria-expanded="editing" @click="editing = !editing">{{ editing ? '접기' : '비율 바꾸기' }}</button>
      </div>
      <div v-if="editing" class="ratios">
        <div v-for="d in LEVELS" :key="d" class="ratio">
          <span>{{ d }} (%)</span>
          <CountStepper :model-value="ratio[d]" :max="100" :step="10" :label="`${d} 문제 비율`" @update:model-value="setRatio(d, $event)" />
        </div>
        <div class="ratio">
          <span :data-bad="sum !== 100">합 {{ sum }}%</span>
          <button v-if="changed" class="text-btn" @click="resetRatio">기본 비율로</button>
        </div>
      </div>
      <p class="note">맞힌 유형에는 어려운 문제를, 처음이거나 틀린 유형에는 쉬운 문제를 먼저 줘요.<template v-if="editing"> 바꾼 비율은 이 기기에 저장돼요.</template></p>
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
        <h2 class="section-title">뽑힌 {{ problems.length }}문제 <span class="hint">{{ levelText(countLevel) }}</span></h2>
        <p v-if="short" class="note">비율대로면 {{ short }}인데, 새 문제가 모자라 가까운 난이도로 채웠어요.</p>
        <template v-for="(p, i) in problems" :key="p.id">
          <h3 v-if="p.chapter_middle !== problems[i - 1]?.chapter_middle" class="chapter">{{ chapterName(p.chapter_middle) }}</h3>
          <ProblemCard :problem="p">
            <template #head>
              <p class="card-head"><b>{{ i + 1 }}</b> {{ p.problem_subtype }} <span class="tag">{{ p.difficulty }}</span> <span class="tag" :data-tone="['wrong', 'missed'].includes(p.reason) ? 'support' : null">{{ REASON[p.reason] }}</span></p>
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
      <WdsButton v-if="step === 1" block :disabled="busy || !ready || wanted > MAX_COUNT || (wanted > 0 && sum !== 100) || !(wanted || extras.length)" @click="next">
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

.units, .types { margin-top: 0; padding: 0; list-style: none; }
.units { border-bottom: 1px solid var(--line-normal-normal); }
.units > li { padding: 10px 0 6px; border-top: 1px solid var(--line-normal-normal); }
.unit { display: flex; align-items: center; gap: 12px; min-height: 46px; }
.check { flex: 1; min-width: 0; display: flex; align-items: center; gap: 12px; min-height: 44px; font: var(--weight-semibold) 16px/1.4 var(--font-sans); cursor: pointer; }
.check input { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--accent); }
.unit-more { margin-left: 32px; min-height: 36px; padding: 0; font-weight: var(--weight-medium); text-align: left; }
.types { margin-left: 32px; }
.type { display: flex; align-items: center; gap: 8px; border-top: 1px solid var(--line-normal-normal); }
.type .pick { flex: none; }
.check--type { padding: 8px 0; }
.levels { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.levels .pick { padding: 10px 0; text-align: center; }
.mix, .ratio { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; font: var(--weight-medium) 15px/1.5 var(--font-sans); font-variant-numeric: tabular-nums; }
.mix { margin-top: 6px; }
.ratios { margin-bottom: 12px; }
.ratio { padding: 6px 0; border-top: 1px solid var(--line-normal-normal); }
.ratio [data-bad='true'] { color: var(--status-negative); }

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
