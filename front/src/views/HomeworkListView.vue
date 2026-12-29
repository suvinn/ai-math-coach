<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useQuizStore } from '@/stores/quiz'
import { useToast } from '@/composables/useToast'
import AppShell from '@/components/common/AppShell.vue'
import PushCard from '@/components/common/PushCard.vue'
import WdsIcon from '@/components/common/WdsIcon.vue'
import { shortDate } from '@/utils/date'

const router = useRouter()
const quiz = useQuizStore()
const { toast, showToast } = useToast()

const homeworks = ref([])
const state = ref('loading')   // loading | ready | error

onMounted(async () => {
  try {
    homeworks.value = unwrap(await api.get('/users/me/homework'))
    state.value = 'ready'
  } catch {
    state.value = 'error'
  }
})

async function open(h) {
  try {
    await quiz.load(h.session_id, { homework: true })
    router.push('/quiz/play')
  } catch {
    showToast('숙제를 불러오지 못했어요', 'negative', 'circle-exclamation')
  }
}
</script>

<template>
  <AppShell :toast="toast">
    <h1 class="page-title">숙제</h1>
    <PushCard @message="showToast" />

    <p v-if="state === 'loading'" class="page-empty">숙제를 불러오는 중…</p>
    <p v-else-if="state === 'error'" class="page-empty">숙제를 불러오지 못했어요. 잠시 뒤에 다시 열어 주세요.</p>
    <p v-else-if="!homeworks.length" class="page-empty">지금은 숙제가 없어요.</p>

    <ul v-else class="list">
      <li v-for="h in homeworks" :key="h.session_id">
        <button class="list-row" @click="open(h)">
          <span class="list-main">
            <span class="list-title">{{ shortDate(h.due_date) }}까지 {{ h.total }}문제</span>
            <span class="list-sub">{{ h.answered ? `${h.answered}문제까지 풀었어요` : '아직 시작하지 않았어요' }}</span>
            <span class="prog"><i :style="{ width: `${(h.answered / h.total) * 100}%` }" /></span>
          </span>
          <WdsIcon name="chevron-right" :size="18" color="var(--label-assistive)" />
        </button>
      </li>
    </ul>
  </AppShell>
</template>
