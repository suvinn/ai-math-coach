<script setup>
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useQuizStore } from '@/stores/quiz'
import { useToast } from '@/composables/useToast'
import FocusShell from '@/components/common/FocusShell.vue'
import WdsButton from '@/components/common/WdsButton.vue'

const router = useRouter()
const quiz = useQuizStore()
const { toast, showToast } = useToast()

if (!quiz.submitResult) router.replace('/')

const result = computed(() => quiz.submitResult)
const loading = ref(false)

// 틀린 문제를 유형별로 센다. 많이 틀린 유형이 먼저 온다.
const wrongSubtypes = computed(() => {
  const counts = {}
  for (const r of result.value.results) {
    if (!r.is_correct) counts[r.problem_subtype] = (counts[r.problem_subtype] || 0) + 1
  }
  return Object.entries(counts).sort((a, b) => b[1] - a[1])
})

async function review() {
  loading.value = true
  try {
    await quiz.startReviewFromSession()
    router.push('/review/play')
  } catch {
    showToast('문제를 불러오지 못했어요', 'negative', 'circle-exclamation')
    loading.value = false
  }
}
</script>

<template>
  <FocusShell title="결과" :back="false" :toast="toast">
    <template v-if="result">
      <div class="score">
        <strong>{{ result.score }}<span> / {{ result.total }}</span></strong>
        <p>{{ wrongSubtypes.length ? '틀린 문제는 오답 노트에 모아 두었어요.' : '모두 맞혔어요!' }}</p>
      </div>

      <template v-if="wrongSubtypes.length">
        <h2 class="section-title">틀린 유형</h2>
        <ul class="list">
          <li v-for="[name, n] in wrongSubtypes" :key="name" class="list-row">
            <span class="list-main"><span class="list-title">{{ name }}</span></span>
            <span class="list-count">{{ n }}문제</span>
          </li>
        </ul>
      </template>
    </template>

    <template #foot>
      <div class="foot-row">
        <WdsButton :variant="wrongSubtypes.length ? 'secondary' : 'primary'" :block="!wrongSubtypes.length" @click="router.push('/')">
          처음으로
        </WdsButton>
        <WdsButton v-if="wrongSubtypes.length" block :disabled="loading" @click="review">
          {{ loading ? '준비 중…' : '틀린 유형 다시 풀기' }}
        </WdsButton>
      </div>
    </template>
  </FocusShell>
</template>

<style scoped>
.score { padding: 20px 0 32px; text-align: center; }
.score strong { font: var(--weight-bold) 52px/1.2 var(--font-sans); letter-spacing: -0.02em; }
.score strong span { font-size: 28px; color: var(--label-assistive); }
.score p { margin: 8px 0 0; font: var(--weight-regular) 15px/1.6 var(--font-sans); color: var(--label-alternative); }
</style>
