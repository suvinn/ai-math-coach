<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useQuizStore } from '@/stores/quiz'
import { useToast } from '@/composables/useToast'
import FocusShell from '@/components/common/FocusShell.vue'
import WdsButton from '@/components/common/WdsButton.vue'
import { chapterName } from '@/utils/chapter'

const route = useRoute()
const router = useRouter()
const quiz = useQuizStore()
const { toast, showToast } = useToast()

const unit = ref(null)
const subtype = ref(null)   // null이면 모든 유형
const count = ref(10)
const creating = ref(false)

onMounted(async () => {
  try {
    const units = unwrap(await api.get('/units'))
    unit.value = units.find((u) => u.chapter_major === route.query.major && u.chapter_middle === route.query.middle)
    if (!unit.value) router.replace('/')
  } catch {
    showToast('단원을 불러오지 못했어요', 'negative', 'circle-exclamation')
  }
})

const options = computed(() => unit.value && [
  { value: null, name: '모든 유형', left: unit.value.total - unit.value.solved },
  ...unit.value.subtypes.map((s) => ({ value: s.problem_subtype, name: s.problem_subtype, left: s.total - s.solved })),
])
const left = computed(() => options.value?.find((o) => o.value === subtype.value)?.left ?? 0)
const willSolve = computed(() => Math.min(count.value, left.value))

async function start() {
  creating.value = true
  try {
    await quiz.createAndLoad({
      chapter_major:   unit.value.chapter_major,
      chapter_middle:  unit.value.chapter_middle,
      problem_subtype: subtype.value || undefined,
      problem_count:   count.value,
    })
    router.push('/quiz/play')
  } catch (e) {
    showToast(e?.response?.data?.message || '문제를 불러오지 못했어요', 'negative', 'circle-exclamation')
    creating.value = false
  }
}
</script>

<template>
  <FocusShell :title="chapterName(route.query.middle)" :toast="toast" @back="router.push('/')">
    <template v-if="unit">
      <h2 class="section-title">문제 수</h2>
      <div class="count-row" role="radiogroup" aria-label="문제 수">
        <button
          v-for="n in [10, 20]" :key="n" class="pick" role="radio"
          :aria-checked="count === n" @click="count = n"
        >{{ n }}문제</button>
      </div>

      <h2 class="section-title">유형</h2>
      <div class="type-list" role="radiogroup" aria-label="유형">
        <button
          v-for="o in options" :key="o.name" class="pick pick--row" role="radio"
          :aria-checked="subtype === o.value" :disabled="!o.left" @click="subtype = o.value"
        >
          <span>{{ o.name }}</span>
          <span class="pick-left">{{ o.left ? `${o.left}문제 남음` : '다 풀었어요' }}</span>
        </button>
      </div>
    </template>

    <template #foot>
      <WdsButton block :disabled="!willSolve || creating" @click="start">
        {{ creating ? '준비 중…' : willSolve ? `${willSolve}문제 풀기` : '남은 문제가 없어요' }}
      </WdsButton>
    </template>
  </FocusShell>
</template>

<style scoped>
.count-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 28px; }
.type-list { display: flex; flex-direction: column; gap: 8px; }
.pick {
  min-height: 48px; padding: 10px 14px;
  border: 1px solid var(--line-normal-normal); border-radius: 12px;
  background: var(--background-normal-normal); color: var(--label-normal);
  font: var(--weight-medium) 15px/1.4 var(--font-sans);
  cursor: pointer;
}
.pick[aria-checked='true'] {
  border-color: var(--accent); background: var(--blue-99); color: var(--accent); font-weight: var(--weight-semibold);
}
.pick:disabled { background: var(--fill-alternative); color: var(--label-assistive); cursor: default; }
.pick--row { display: flex; align-items: center; justify-content: space-between; gap: 12px; text-align: left; }
.pick-left { flex: none; font: var(--weight-regular) 13px/1.4 var(--font-sans); color: var(--label-assistive); }
</style>
