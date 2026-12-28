<script setup>
// 유형 이름과 푼 문제, 틀린 문제, 안 푼 문제 수
defineProps({ subtype: { type: Object, required: true } })
const STATE = { support: '보충 필요', check: '확인 필요', done: '보충 끝' }
</script>

<template>
  <span class="main">
    <span class="name">{{ subtype.problem_subtype }} <span v-if="STATE[subtype.state]" class="tag" :data-tone="subtype.state">{{ STATE[subtype.state] }}</span></span>
    <span class="nums">
      <span :data-on="subtype.solved > 0">푼 {{ subtype.solved }}</span>
      <span v-if="subtype.wrong" data-tone="wrong">틀린 {{ subtype.wrong }}</span>
      <span>안 푼 {{ subtype.total - subtype.solved }}<template v-if="subtype.given > subtype.solved"> (숙제 중 {{ subtype.given - subtype.solved }})</template></span>
    </span>
  </span>
</template>

<style scoped>
.main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.name { font: var(--weight-medium) 15px/1.45 var(--font-sans); }
.name .tag { display: inline-block; padding: 2px 6px; vertical-align: 1px; }
.nums { display: flex; flex-wrap: wrap; gap: 0 10px; font: var(--weight-regular) 13px/1.5 var(--font-sans); color: var(--label-assistive); font-variant-numeric: tabular-nums; }
.nums [data-on='true'] { color: var(--label-normal); font-weight: var(--weight-semibold); }
.nums [data-tone='wrong'] { color: var(--status-negative); font-weight: var(--weight-semibold); }
</style>
