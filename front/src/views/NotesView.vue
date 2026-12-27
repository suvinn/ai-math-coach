<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import api, { unwrap } from '@/api'
import { useQuizStore } from '@/stores/quiz'
import AppShell from '@/components/common/AppShell.vue'
import WdsIcon from '@/components/common/WdsIcon.vue'
import { chapterName } from '@/utils/chapter'

const router = useRouter()
const quiz = useQuizStore()

const notes = ref([])
const state = ref('loading')   // loading | ready | error

onMounted(async () => {
  try {
    notes.value = unwrap(await api.get('/users/me/wrong-notes'))
    state.value = 'ready'
  } catch {
    state.value = 'error'
  }
})

// 같은 유형끼리 묶는다. 최근에 틀린 유형이 먼저 온다.
function groupBySubtype(rows) {
  const groups = new Map()
  for (const n of rows) {
    const key = `${n.chapter_middle}/${n.problem_subtype}`
    if (!groups.has(key)) groups.set(key, { key, ...n, notes: [] })
    groups.get(key).notes.push(n)
  }
  return [...groups.values()]
}

const unsolved = computed(() => notes.value.filter((n) => !n.solved))
const sections = computed(() => [
  { title: `다시 풀 문제 ${unsolved.value.length}개`, groups: groupBySubtype(unsolved.value) },
  { title: '다시 맞힌 문제', groups: groupBySubtype(notes.value.filter((n) => n.solved)) },
].filter((s) => s.groups.length))

function open(group) {
  quiz.startReview(group.notes.map((n) => ({
    subtype: n.problem_subtype, problemId: n.problem_id, sessionId: n.session_id, s1: null, mid: null, s2: null,
  })))
  router.push('/review/play')
}
</script>

<template>
  <AppShell>
    <h1 class="page-title">오답 노트</h1>

    <p v-if="state === 'loading'" class="page-empty">오답을 불러오는 중…</p>
    <p v-else-if="state === 'error'" class="page-empty">오답을 불러오지 못했어요. 잠시 뒤에 다시 열어 주세요.</p>
    <p v-else-if="!notes.length" class="page-empty">틀린 문제가 여기에 모여요.</p>

    <section v-for="s in sections" v-else :key="s.title" class="list-section">
      <h2 class="section-title">{{ s.title }}</h2>
      <ul class="list">
        <li v-for="g in s.groups" :key="g.key">
          <button class="list-row" @click="open(g)">
            <span class="list-main">
              <span class="list-title">{{ g.problem_subtype }}</span>
              <span class="list-sub">{{ chapterName(g.chapter_middle) }}</span>
            </span>
            <span class="list-count">{{ g.notes.length }}문제</span>
            <WdsIcon name="chevron-right" :size="18" color="var(--label-assistive)" />
          </button>
        </li>
      </ul>
    </section>
  </AppShell>
</template>
