<script setup>
// 소단원 하나의 유형을 모두 늘어놓고 푼 문제와 안 푼 문제를 보여 준다.
import SubtypeLine from './SubtypeLine.vue'
import { chapterName } from '@/utils/chapter'

defineProps({ unit: { type: Object, required: true } })
</script>

<template>
  <details class="unit" open>
    <summary>
      <span class="unit-name">{{ chapterName(unit.chapter_middle) }}</span>
      <span class="unit-sub">{{ unit.subtypes.length }}유형 중 {{ unit.subtypes.filter((s) => s.solved).length }}유형 풀었어요</span>
    </summary>
    <ul>
      <li v-for="s in unit.subtypes" :key="s.problem_subtype">
        <SubtypeLine :subtype="s" />
      </li>
    </ul>
  </details>
</template>

<style scoped>
.unit { margin-bottom: 24px; }
summary { padding: 8px 0; cursor: pointer; }
.unit-name { font: var(--weight-semibold) 16px/1.5 var(--font-sans); }
.unit-sub { margin-left: 8px; font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-alternative); }
ul { margin: 0; padding: 0; list-style: none; }
li { padding: 10px 0; border-top: 1px solid var(--line-normal-normal); }
</style>
