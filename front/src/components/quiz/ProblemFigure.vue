<script setup>
// 문제에 딸린 그림(SVG). 서버가 도형과 글자만 있는 그림인지 확인하고 저장한 것만 온다.
// 그림은 선 색과 강조 색 두 가지로만 그려져 있어서, 여기서 앱 색으로 바꾼다.
defineProps({
  svg: { type: String, required: true },
  small: { type: Boolean, default: false },   // 보기 안에 넣는 그림
})
</script>

<template>
  <span class="figure" :class="{ small }" v-html="svg" />
</template>

<style scoped>
.figure { display: block; width: 100%; max-width: 300px; margin: 0 auto; color: var(--label-normal); }
.figure.small { max-width: 220px; margin: 0; }
.figure :deep(svg) { display: block; width: 100%; height: auto; }
.figure :deep(text) { font-family: var(--font-sans); }
.figure :deep([stroke="#1f2430"]) { stroke: currentColor; }
.figure :deep(:is(text, [fill="#1f2430"])) { fill: currentColor; }
.figure :deep([stroke="#2456c4"]) { stroke: var(--accent); }
.figure :deep([fill="#2456c4"]) { fill: var(--accent); }
@media print { .figure { break-inside: avoid; } }
</style>
