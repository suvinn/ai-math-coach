<script setup>
import { computed } from 'vue'
import InlineTex from '@/components/common/InlineTex.vue'
import { parseCircledOptions } from '@/utils/circledOptions'

// 틀린 문제 하나: 무엇을 묻는 문제였고, 무엇을 골랐고, 왜 틀렸는지
const props = defineProps({ mistake: { type: Object, required: true } })

const picked = computed(() => {
  const label = props.mistake.user_answer
  if (!label) return '없음'
  const option = parseCircledOptions(props.mistake.question_with_options)?.find((o) => o.label === label)
  return option ? `${option.label} ${option.text}` : label
})
</script>

<template>
  <span class="mistake">
    <span><InlineTex :text="mistake.question_text" /></span>
    <span class="answers">고른 답 <InlineTex :text="picked" /> · 정답 <InlineTex :text="mistake.answer" /></span>
    <span v-if="mistake.reason"><InlineTex :text="mistake.reason" /></span>
  </span>
</template>

<style scoped>
.mistake { display: flex; flex-direction: column; min-width: 0; margin-top: 6px; padding-left: 10px; border-left: 2px solid var(--line-normal-strong); word-break: keep-all; font: var(--weight-regular) 14px/1.7 var(--font-sans); }
.mistake > span { min-width: 0; overflow-x: auto; overflow-y: hidden; }
.answers { color: var(--label-alternative); }
</style>
