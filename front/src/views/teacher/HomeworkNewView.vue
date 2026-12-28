<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useToast } from '@/composables/useToast'
import FocusShell from '@/components/common/FocusShell.vue'
import InlineTex from '@/components/common/InlineTex.vue'
import ProblemText from '@/components/quiz/ProblemText.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import { chapterName } from '@/utils/chapter'
import { isoDay, shortDate } from '@/utils/date'

const route = useRoute()
const router = useRouter()
const { toast, showToast } = useToast()

const student = ref(null)
const saving = ref(false)

const dueDate  = ref(isoDay(3))
const extras   = ref([])     // 보충·확인 유형. shown은 읽어 볼 문제, rest는 바꿔 볼 문제, picked는 내기로 한 문제 번호
const unitIdx  = ref(0)
const subtypes = ref([])     // 비어 있으면 단원 전체
const typed    = ref(null)   // 직접 정한 진도 문제 수. null이면 고른 유형마다 하나씩 낸다

onMounted(async () => {
  try {
    const data = unwrap(await api.get(`/teacher/students/${route.params.id}`))
    extras.value = data.suggestions.filter((s) => s.count).map((s) => ({ ...s, open: false, shown: [], rest: [], picked: [] }))
    // 진도는 아직 마치지 않은 첫 목표 단원으로 맞춘다.
    const goal = data.goals.find((g) => !g.finished_on)
    unitIdx.value = Math.max(0, data.units.findIndex((u) => u.chapter_middle === goal?.chapter_middle && u.chapter_major === goal?.chapter_major))
    student.value = data
  } catch {
    showToast('학생 기록을 불러오지 못했어요', 'negative', 'circle-exclamation')
  }
})

const unit = computed(() => student.value?.units[unitIdx.value])
const pickedCount = computed(() => extras.value.reduce((sum, e) => sum + e.picked.length, 0))
const total = computed(() => count.value + pickedCount.value)

const MAX_COUNT = 50   // 서버의 ProgressSerializer와 같다
const chosen = computed(() => unit.value?.subtypes.filter((s) => !subtypes.value.length || subtypes.value.includes(s.problem_subtype)) ?? [])
const limit = computed(() => Math.min(MAX_COUNT, chosen.value.reduce((sum, s) => sum + s.total - s.given, 0)))   // 낼 수 있는 새 문제 수
const perType = computed(() => Math.min(chosen.value.filter((s) => s.total > s.given).length, limit.value))   // 새 문제가 남은 유형 수
/** 진도 문제 수. 0이면 내지 않는다. */
const count = computed(() => typed.value === null ? perType.value : Math.min(typed.value, limit.value))

function setCount(value) {
  typed.value = Math.min(limit.value, Math.max(0, Math.trunc(Number(value)) || 0))
}
function onCountInput(event) {
  setCount(event.target.value)
  event.target.value = count.value   // 범위를 넘게 적으면 칸의 숫자도 되돌린다
}

function toggle(list, value) {
  const i = list.indexOf(value)
  if (i >= 0) list.splice(i, 1)
  else list.push(value)
}

async function openExtra(extra) {
  extra.open = !extra.open
  if (!extra.open || extra.shown.length) return
  try {
    const { chapter_middle, problem_subtype, purpose } = extra
    const problems = unwrap(await api.get(`/teacher/students/${route.params.id}/candidates`, {
      params: { chapter_middle, problem_subtype, purpose },
    }))
    extra.shown = problems.slice(0, extra.count)
    extra.rest = problems.slice(extra.count)
  } catch {
    extra.open = false
    showToast('문제를 불러오지 못했어요', 'negative', 'circle-exclamation')
  }
}

/** 이 자리의 문제를 다른 문제로 바꾼다. 뺀 문제는 맨 뒤로 보내 다시 볼 수 있다. */
function swap(extra, i) {
  const [old] = extra.shown.splice(i, 1, extra.rest.shift())
  extra.rest.push(old)
  extra.picked = extra.picked.filter((id) => id !== old.id)
}

async function submit() {
  saving.value = true
  try {
    const made = unwrap(await api.post(`/teacher/students/${route.params.id}/homework`, {
      due_date: dueDate.value,
      progress: count.value ? {
        chapter_major: unit.value.chapter_major, chapter_middle: unit.value.chapter_middle,
        subtypes: subtypes.value, count: count.value,
      } : null,
      // 화면에 놓인 순서대로 낸다.
      extras: extras.value.filter((e) => e.picked.length).map((e) => ({
        purpose: e.purpose, problem_ids: e.shown.map((p) => p.id).filter((id) => e.picked.includes(id)),
      })),
    }))
    router.replace(`/teacher/homework/${made.id}`)
  } catch (e) {
    showToast(e?.response?.data?.message || '숙제를 내지 못했어요', 'negative', 'circle-exclamation')
    saving.value = false
  }
}
</script>

<template>
  <FocusShell title="숙제 내기" :toast="toast" @back="router.push(`/teacher/students/${route.params.id}`)">
    <template v-if="student">
      <h2 class="section-title">언제까지</h2>
      <input v-model="dueDate" class="input block" type="date" aria-label="숙제 마감 날짜" />

      <template v-if="extras.length">
        <h2 class="section-title">보충과 확인 <span class="hint">읽어 보고 고른 문제만 나가요</span></h2>
        <div class="picks block">
          <section v-for="e in extras" :key="e.chapter_middle + e.problem_subtype" class="extra">
            <button class="extra-head" :aria-expanded="e.open" @click="openExtra(e)">
              <span class="pick-main">
                {{ e.problem_subtype }}
                <small>
                  {{ e.purpose === 'support' ? '보충' : '확인' }} {{ e.count }}문제쯤이 알맞아요<template v-if="!e.ready"> · {{ shortDate(e.ready_on) }}부터가 좋아요</template>
                </small>
              </span>
              <span class="tag" :data-tone="e.picked.length ? 'done' : e.purpose">{{ e.picked.length ? `${e.picked.length}문제 고름` : e.open ? '접기' : '문제 보기' }}</span>
            </button>

            <template v-if="e.open">
              <article v-for="(p, i) in e.shown" :key="p.id" class="candidate">
                <ProblemText :problem="p" />
                <details>
                  <summary>난이도 {{ p.difficulty }} · 정답과 해설</summary>
                  <p><b>정답 <InlineTex :text="p.answer" /></b></p>
                  <p><InlineTex :text="p.explanation" /></p>
                </details>
                <div class="candidate-foot">
                  <button class="pick" :aria-pressed="e.picked.includes(p.id)" @click="toggle(e.picked, p.id)">
                    {{ e.picked.includes(p.id) ? '낼 문제예요' : '이 문제 내기' }}
                  </button>
                  <button v-if="e.rest.length" class="text-btn" @click="swap(e, i)">다른 문제로 바꾸기</button>
                </div>
              </article>
              <button v-if="e.rest.length" class="text-btn more" @click="e.shown.push(e.rest.shift())">
                문제 하나 더 보기 (남은 새 문제 {{ e.rest.length }}개)
              </button>
            </template>
          </section>
        </div>
      </template>

      <template v-if="unit">
        <h2 class="section-title">진도 단원</h2>
        <select v-model="unitIdx" class="input block" aria-label="진도 단원" @change="subtypes = []">
          <option v-for="(u, i) in student.units" :key="u.chapter_middle" :value="i">{{ chapterName(u.chapter_middle) }}</option>
        </select>

        <h2 class="section-title">진도 문제 수 <span class="hint">덜 낸 유형부터 골고루 나가요</span></h2>
        <div class="counts">
          <button class="pick" aria-label="한 문제 줄이기" :disabled="!count" @click="setCount(count - 1)">−</button>
          <input class="input" type="number" inputmode="numeric" min="0" :max="limit" aria-label="진도 문제 수" :value="count" @focus="$event.target.select()" @change="onCountInput" />
          <button class="pick" aria-label="한 문제 늘리기" :disabled="count >= limit" @click="setCount(count + 1)">+</button>
        </div>
        <div class="presets block">
          <button class="pick" :aria-pressed="typed === null" @click="typed = null">유형마다 하나씩 · {{ perType }}문제</button>
          <button class="pick" :aria-pressed="typed === 0" @click="typed = 0">진도 없음</button>
        </div>
      </template>

      <template v-if="unit && typed !== 0">
        <h2 class="section-title">배운 유형 <span class="hint">고르지 않으면 단원 전체에서 내요</span></h2>
        <div class="picks">
          <button
            v-for="s in unit.subtypes" :key="s.problem_subtype" class="pick pick--row"
            :aria-pressed="subtypes.includes(s.problem_subtype)" @click="toggle(subtypes, s.problem_subtype)"
          >
            {{ s.problem_subtype }}
            <small>{{ s.given ? `${s.given}문제 냄` : '아직 안 냄' }}</small>
          </button>
        </div>
      </template>
    </template>

    <template #foot>
      <WdsButton block :disabled="!student || !total || !dueDate || saving" @click="submit">
        {{ saving ? '내는 중…' : pickedCount ? `진도 ${count}문제, 보충 ${pickedCount}문제 내기` : `${total}문제 내기` }}
      </WdsButton>
    </template>
  </FocusShell>
</template>

<style scoped>
.block { margin-bottom: 28px; }
.picks { display: flex; flex-direction: column; gap: 8px; }
.pick-main { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
.pick small, .extra-head small { font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-alternative); }
.pick--row { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.pick--row small { flex: none; }
.counts { display: grid; grid-template-columns: 56px 1fr 56px; gap: 8px; }
.counts .pick { padding: 10px 0; font-size: 20px; text-align: center; }
.counts .pick:disabled { opacity: .4; cursor: default; }
.counts .input { text-align: center; font-weight: var(--weight-semibold); appearance: textfield; }
.counts .input::-webkit-inner-spin-button { appearance: none; }
.presets { display: grid; grid-template-columns: 1.7fr 1fr; gap: 8px; margin-top: 8px; }
.presets .pick { padding: 10px 6px; text-align: center; }
.hint { font-weight: var(--weight-regular); color: var(--label-assistive); }

.extra { border: 1px solid var(--line-normal-normal); border-radius: 12px; }
.extra-head {
  display: flex; align-items: center; gap: 10px; width: 100%; min-height: 48px; padding: 12px 14px;
  border: 0; background: transparent; color: var(--label-normal);
  font: var(--weight-semibold) 15px/1.4 var(--font-sans); text-align: left; cursor: pointer;
}
.candidate { margin: 0 14px; padding: 14px 0; border-top: 1px solid var(--line-normal-normal); }
.candidate p { margin: 0; overflow-x: auto; overflow-y: hidden; font: var(--weight-regular) 14px/1.8 var(--font-sans); white-space: pre-wrap; }
.candidate summary { margin-top: 6px; cursor: pointer; font: var(--weight-medium) 14px/36px var(--font-sans); color: var(--label-alternative); }
.candidate-foot { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; margin-top: 6px; }
.more { margin: 0 14px 6px; }
</style>
