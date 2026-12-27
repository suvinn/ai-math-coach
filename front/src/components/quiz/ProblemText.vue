<script setup>
import { computed } from 'vue'
import InlineTex from '@/components/common/InlineTex.vue'
import { parseCircledOptions, parseOptionPreamble } from '@/utils/circledOptions'

// 문제와 보기를 읽기만 하는 모양으로 보여 준다. (숙제 결과, 보고서)
const props = defineProps({ problem: { type: Object, required: true } })

const options = computed(() => parseCircledOptions(props.problem.question_with_options))
const condition = computed(() => parseOptionPreamble(props.problem.question_with_options, props.problem.question_text))
</script>

<template>
  <div class="ptext">
    <div><InlineTex :text="problem.question_text" /></div>
    <div v-if="condition" class="ptext-condition"><InlineTex :text="condition" /></div>
    <ol v-if="options">
      <li v-for="o in options" :key="o.label">{{ o.label }} <InlineTex :text="o.text" /></li>
    </ol>
  </div>
</template>

<style scoped>
.ptext { min-width: 0; overflow-x: auto; overflow-y: hidden; padding: 2px 0; font: var(--weight-regular) 15px/1.7 var(--font-sans); word-break: keep-all; }
.ptext-condition { margin-top: 6px; white-space: pre-line; color: var(--label-alternative); }
.ptext ol { display: flex; flex-wrap: wrap; gap: 4px 18px; margin: 8px 0 0; padding: 0; list-style: none; }
</style>
