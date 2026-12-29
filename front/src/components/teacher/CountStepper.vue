<script setup>
// 문제 수를 정하는 칸: 빼기, 직접 적기, 더하기
const props = defineProps({
  modelValue: { type: Number, required: true },
  min: { type: Number, default: 0 },
  max: { type: Number, required: true },
  step: { type: Number, default: 1 },
  label: { type: String, required: true },
})
const emit = defineEmits(['update:modelValue'])

function onInput(event) {
  const value = Math.min(props.max, Math.max(props.min, Math.trunc(Number(event.target.value)) || 0))
  emit('update:modelValue', value)
  event.target.value = value   // 범위를 넘게 적으면 칸의 숫자도 되돌린다
}
</script>

<template>
  <span class="stepper" role="group" :aria-label="label" :data-on="modelValue > 0">
    <button type="button" aria-label="빼기" :disabled="modelValue <= min" @click="emit('update:modelValue', Math.max(min, modelValue - step))">−</button>
    <input type="number" inputmode="numeric" :min="min" :max="max" :aria-label="label" :value="modelValue" @focus="$event.target.select()" @change="onInput" />
    <button type="button" aria-label="더하기" :disabled="modelValue >= max" @click="emit('update:modelValue', Math.min(max, modelValue + step))">+</button>
  </span>
</template>

<style scoped>
.stepper { flex: none; display: inline-flex; border: 1px solid var(--line-normal-normal); border-radius: 12px; overflow: hidden; background: var(--background-normal-normal); }
.stepper[data-on='true'] { border-color: var(--accent); background: var(--blue-99); }
button { width: 40px; height: 44px; padding: 0; border: 0; background: transparent; color: var(--label-normal); font: var(--weight-medium) 20px/1 var(--font-sans); cursor: pointer; }
button:disabled { color: var(--label-disable, var(--label-assistive)); opacity: .5; cursor: default; }
input { width: 32px; height: 44px; padding: 0; border: 0; background: transparent; color: var(--label-assistive); font: var(--weight-semibold) 16px/1 var(--font-sans); text-align: center; appearance: textfield; }
.stepper[data-on='true'] input { color: var(--accent); }
input::-webkit-inner-spin-button { appearance: none; }
</style>
