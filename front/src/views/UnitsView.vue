<script setup>
import { onMounted, ref } from 'vue'
import api, { unwrap } from '@/api'
import AppShell from '@/components/common/AppShell.vue'
import WdsIcon from '@/components/common/WdsIcon.vue'
import { chapterName } from '@/utils/chapter'

const units = ref([])
const state = ref('loading')   // loading | ready | error

onMounted(async () => {
  try {
    units.value = unwrap(await api.get('/units'))
    state.value = 'ready'
  } catch {
    state.value = 'error'
  }
})
</script>

<template>
  <AppShell>
    <h1 class="page-title">문제 풀기</h1>

    <p v-if="state === 'loading'" class="page-empty">단원을 불러오는 중…</p>
    <p v-else-if="state === 'error'" class="page-empty">단원을 불러오지 못했어요. 잠시 뒤에 다시 열어 주세요.</p>
    <p v-else-if="!units.length" class="page-empty">아직 풀 수 있는 단원이 없어요.</p>

    <ul v-else class="list">
      <li v-for="u in units" :key="u.chapter_major + u.chapter_middle">
        <router-link
          class="list-row"
          :to="{ path: '/quiz/setup', query: { major: u.chapter_major, middle: u.chapter_middle } }"
        >
          <span class="list-main">
            <span class="list-title">{{ chapterName(u.chapter_middle) }}</span>
            <span class="list-sub">{{ u.total }}문제 중 {{ u.solved }}문제 풀었어요</span>
            <span class="prog"><i :style="{ width: `${(u.solved / u.total) * 100}%` }" /></span>
          </span>
          <WdsIcon name="chevron-right" :size="18" color="var(--label-assistive)" />
        </router-link>
      </li>
    </ul>
  </AppShell>
</template>
