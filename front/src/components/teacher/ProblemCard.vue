<script setup>
// 내기 전에 읽어 보는 문제: 문제와 보기, 접어 둔 정답과 해설, 아래쪽 버튼
import InlineTex from '@/components/common/InlineTex.vue'
import ProblemText from '@/components/quiz/ProblemText.vue'

defineProps({ problem: { type: Object, required: true } })
</script>

<template>
  <article class="card">
    <slot name="head" />
    <ProblemText :problem="problem" />
    <details>
      <summary>정답과 해설</summary>
      <p><b>정답 <InlineTex :text="problem.answer" /></b></p>
      <p><InlineTex :text="problem.explanation" /></p>
    </details>
    <div class="foot"><slot /></div>
  </article>
</template>

<style scoped>
.card { padding: 14px 0; border-top: 1px solid var(--line-normal-normal); }
p { margin: 0; overflow-x: auto; overflow-y: hidden; font: var(--weight-regular) 14px/1.8 var(--font-sans); white-space: pre-wrap; }
summary { margin-top: 6px; cursor: pointer; font: var(--weight-medium) 14px/36px var(--font-sans); color: var(--label-alternative); }
.foot { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 6px; }
</style>
