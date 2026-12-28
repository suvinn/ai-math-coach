<script setup>
import InlineTex from '@/components/common/InlineTex.vue'
import ProblemFigure from './ProblemFigure.vue'

// 보기 하나의 내용. 그림이 있는 보기는 글 대신 그림을 보여 주고, 그림 앞에 쓸 글이 있으면 함께 쓴다.
defineProps({
  text: { type: String, required: true },
  figure: { type: Object, default: null },   // { text, svg }
})
</script>

<template>
  <InlineTex v-if="!figure" :text="text" />
  <template v-else>
    <InlineTex v-if="figure.text" :text="figure.text" />
    <ProblemFigure :svg="figure.svg" small />
  </template>
</template>
