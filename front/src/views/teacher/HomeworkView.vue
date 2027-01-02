<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useToast } from '@/composables/useToast'
import FocusShell from '@/components/common/FocusShell.vue'
import TypeResult from '@/components/teacher/TypeResult.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import { isoDay, shortDate } from '@/utils/date'
import { NOTICE, RETRY_LABEL, TYPE_GROUPS, groupByType, nextClassDay, retryState } from '@/utils/homework'

const route = useRoute()
const router = useRouter()
const { toast, showToast } = useToast()

const homework = ref(null)
const asking = ref('')       // 아래에 펼친 것: again(재출제), remove(취소)
const busy = ref(false)
const dueDate = ref(nextClassDay())

onMounted(async () => {
  try {
    homework.value = unwrap(await api.get(`/teacher/homework/${route.params.id}`))
  } catch {
    showToast('숙제를 불러오지 못했어요', 'negative', 'circle-exclamation')
  }
})

const done = computed(() => !!homework.value?.completed_at)
const types = computed(() => groupByType(homework.value))
const groups = computed(() => TYPE_GROUPS.map((g) => ({ ...g, types: types.value.filter((t) => t.group === g.key) })).filter((g) => g.types.length))
const right = computed(() => types.value.filter((t) => t.group === 'right'))
const wrong = computed(() => homework.value.problems.filter((p) => p.is_correct === false))
const saveFailed = () => showToast('저장하지 못했어요', 'negative', 'circle-exclamation')

const summary = computed(() => {
  const h = homework.value
  if (!done.value) return h.answered ? `${h.total}문제를 냈고 ${h.answered}문제까지 풀었어요.` : `${h.total}문제를 냈고 아직 시작하지 않았어요.`
  if (!wrong.value.length) return `${h.total}문제를 다 맞혔어요.`
  return `${h.total}문제 중 ${h.score}문제를 맞혔어요. 틀린 ${wrong.value.length}문제는 지금 이래요.`
})

function goBack() {
  router.push(homework.value ? `/teacher/students/${homework.value.student_id}` : '/teacher')
}

/** 재출제: 문제와 풀던 답은 그대로 두고 마감일만 바꿔 다시 낸다. */
async function giveAgain() {
  busy.value = true
  try {
    Object.assign(homework.value, unwrap(await api.patch(`/teacher/homework/${homework.value.id}`, { due_date: dueDate.value })))
    asking.value = ''
    showToast(`${shortDate(dueDate.value)}까지 다시 냈어요`)
  } catch (e) {
    showToast(e?.response?.data?.message || '다시 내지 못했어요', 'negative', 'circle-exclamation')
  } finally {
    busy.value = false
  }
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
      <p class="summary">{{ summary }}</p>
      <p v-if="!done && NOTICE[homework.notice]" class="summary" :data-notice="homework.notice">{{ NOTICE[homework.notice] }}</p>

      <template v-if="done">
        <ul v-if="wrong.length" class="counts">
          <li v-for="(label, state) in RETRY_LABEL" :key="state" :data-state="state">
            <b>{{ wrong.filter((p) => retryState(p) === state).length }}</b>{{ label }}
          </li>
        </ul>
        <section v-for="g in groups" :key="g.key" class="group">
          <h2>{{ g.title }} {{ g.types.length }}</h2>
          <p>{{ g.hint }}</p>
          <TypeResult v-for="(t, i) in g.types" :key="t.key" :type="t" done :open="g.key === 'wrong' && !i" @failed="saveFailed" />
        </section>
        <WdsButton v-if="wrong.length" block class="next" @click="router.push(`/teacher/students/${homework.student_id}/homework`)">다음 숙제 내기</WdsButton>
        <details v-if="right.length" class="right" :open="!wrong.length">
          <summary>다 맞힌 유형 {{ right.length }}개</summary>
          <TypeResult v-for="t in right" :key="t.key" :type="t" done />
        </details>
      </template>
      <section v-else class="group">
        <h2>낸 유형 {{ types.length }}</h2>
        <TypeResult v-for="t in types" :key="t.key" :type="t" :done="false" />
      </section>

      <div v-if="!done" class="remove">
        <template v-if="!asking">
          <WdsButton block @click="asking = 'again'">재출제하기</WdsButton>
          <button class="text-btn text-btn--quiet" @click="asking = 'remove'">숙제 취소하기</button>
        </template>
        <template v-else-if="asking === 'again'">
          <p class="line">같은 {{ homework.total }}문제를 마감일만 바꿔 다시 내요. 풀던 답은 그대로 남아요.</p>
          <label class="line due">언제까지<input v-model="dueDate" class="input" type="date" :min="isoDay()" /></label>
          <div class="foot-row">
            <WdsButton variant="secondary" @click="asking = ''">그대로 두기</WdsButton>
            <WdsButton :disabled="busy || !dueDate" @click="giveAgain">다시 내기</WdsButton>
          </div>
        </template>
        <template v-else>
          <p class="line">학생이 풀던 답도 함께 사라져요. 취소할까요?</p>
          <div class="foot-row">
            <WdsButton variant="secondary" @click="asking = ''">그대로 두기</WdsButton>
            <WdsButton variant="secondary" @click="remove">숙제 취소</WdsButton>
          </div>
        </template>
      </div>
    </template>
  </FocusShell>
</template>

<style scoped>
.page-title { margin-bottom: 6px; }
.summary[data-notice='failed'], .summary[data-notice='off'] { color: var(--status-cautionary); }
.summary { margin: 0; font: var(--weight-regular) 15px/1.6 var(--font-sans); color: var(--label-alternative); }
.counts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin: 14px 0 0; padding: 0; list-style: none; }
.counts li { padding: 12px; border-radius: 12px; background: var(--fill-alternative); font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-alternative); }
.counts b { display: block; font: var(--weight-bold) 22px/1.3 var(--font-sans); color: var(--label-normal); }
.counts [data-state='wrong'] b { color: var(--status-negative); }
.counts [data-state='none'] b { color: var(--status-cautionary); }
.counts [data-state='solved'] b { color: var(--status-positive); }
.group { margin-top: 28px; }
.group h2 { margin: 0; font: var(--weight-bold) 17px/1.5 var(--font-sans); }
.group > p { margin: 0; font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-alternative); word-break: keep-all; }
.next { margin-top: 28px; }
.right { margin-top: 20px; }
.right > summary { min-height: 44px; cursor: pointer; font: var(--weight-medium) 15px/44px var(--font-sans); color: var(--label-alternative); }
.line { margin: 0; font: var(--weight-regular) 14px/1.8 var(--font-sans); color: var(--label-alternative); }
.due { display: flex; flex-direction: column; gap: 4px; width: 100%; }
.remove { padding: 24px 0; display: flex; flex-direction: column; gap: 12px; align-items: flex-start; }
</style>
