<!-- 📄 src/components/common/ConditionBox.vue -->
<script setup>
import InlineTex from './InlineTex.vue'

// 문제 문장과 ①~⑤ 선택지 사이의 <보기>: (가)(나)(다) 설명이나 고를 수의 목록.
// 줄바꿈은 데이터에 있는 그대로 보여 준다.
defineProps({
  text: { type: String, default: '' },
})
</script>

<template>
  <div class="condition-box">
    <div class="condition-label">보기</div>
    <div class="condition-text"><InlineTex :text="text" /></div>
  </div>
</template>

<style scoped>
.condition-box {
  padding: 12px 16px;
  border-radius: 12px;
  box-shadow: inset 0 0 0 1px var(--line-normal-normal);
  text-align: left;
}
.condition-label {
  margin-bottom: 6px;
  font: var(--weight-semibold) 13px/1.4 var(--font-sans);
  color: var(--label-alternative);
}
.condition-text {
  overflow-x: auto;
  overflow-y: hidden;
  font: var(--weight-regular) 15px/1.9 var(--font-sans);
  color: var(--label-normal);
  white-space: pre-line;
  word-break: keep-all;
}
</style>
