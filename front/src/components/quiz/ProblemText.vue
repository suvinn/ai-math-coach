<script setup>
import { computed } from 'vue'
import InlineTex from '@/components/common/InlineTex.vue'
import OptionText from './OptionText.vue'
import ProblemFigure from './ProblemFigure.vue'
import { parseCircledOptions, parseOptionPreamble } from '@/utils/circledOptions'

// 문제와 보기를 읽기만 하는 모양으로 보여 준다. (숙제 결과, 보고서)
const props = defineProps({ problem: { type: Object, required: true } })

const options = computed(() => parseCircledOptions(props.problem.question_with_options))
const condition = computed(() => parseOptionPreamble(props.problem.question_with_options, props.problem.question_text))
</script>

<template>
  <div class="ptext">
    <div><InlineTex :text="problem.question_text" /></div>
    <ProblemFigure v-if="problem.figure" :svg="problem.figure" class="ptext-figure" />
    <div v-if="condition" class="ptext-condition"><InlineTex :text="condition" /></div>
    <ol v-if="options" :class="{ drawn: problem.option_figures?.length }">
      <li v-for="(o, i) in options" :key="o.label">{{ o.label }} <span><OptionText :text="o.text" :figure="problem.option_figures?.[i]" /></span></li>
    </ol>
  </div>
</template>

<style scoped>
.ptext { min-width: 0; overflow-x: auto; overflow-y: hidden; padding: 2px 0; font: var(--weight-regular) 15px/1.7 var(--font-sans); word-break: keep-all; }
.ptext-condition { margin-top: 6px; white-space: pre-line; color: var(--label-alternative); }
.ptext ol { display: flex; flex-wrap: wrap; gap: 4px 18px; margin: 8px 0 0; padding: 0; list-style: none; }
.ptext-figure { max-width: 260px; margin: 10px 0; }
.ptext .drawn { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); }
.ptext .drawn li { display: flex; align-items: center; gap: 8px; }
.ptext .drawn li > span { flex: 1; }
@media print { .ptext-figure { max-width: 200px; margin: 6px 0; } }
</style>
