<script setup>
import { onMounted, ref } from 'vue'
import api, { unwrap } from '@/api'
import AppShell from '@/components/common/AppShell.vue'
import WdsIcon from '@/components/common/WdsIcon.vue'
import { shortDate } from '@/utils/date'

const students = ref([])
const state = ref('loading')

onMounted(async () => {
  try {
    students.value = unwrap(await api.get('/teacher/students'))
    state.value = 'ready'
  } catch {
    state.value = 'error'
  }
})

function homeworkText(h) {
  if (!h) return '낸 숙제가 없어요'
  if (h.completed_at) return `지난 숙제 ${h.total}문제 중 ${h.score}문제 맞힘`
  return `${shortDate(h.due_date)}까지 숙제 · ${h.total}문제 중 ${h.answered}문제 품`
}
</script>

<template>
  <AppShell :tabs="false">
    <h1 class="page-title">학생</h1>
    <p v-if="state === 'loading'" class="page-empty">학생을 불러오는 중…</p>
    <p v-else-if="state === 'error'" class="page-empty">학생을 불러오지 못했어요. 잠시 뒤에 다시 열어 주세요.</p>
    <p v-else-if="!students.length" class="page-empty">아직 가입한 학생이 없어요.</p>
    <ul v-else class="list">
      <li v-for="s in students" :key="s.id">
        <router-link class="list-row" :to="`/teacher/students/${s.id}`">
          <span class="list-main">
            <span class="list-title">{{ s.name }}</span>
            <span class="list-sub">{{ homeworkText(s.homework) }}</span>
          </span>
          <span v-if="s.todo" class="tag" data-tone="support">보충·확인 {{ s.todo }}</span>
          <WdsIcon name="chevron-right" :size="18" color="var(--label-assistive)" />
        </router-link>
      </li>
    </ul>
  </AppShell>
</template>
