<script setup>
import { ref } from 'vue'
import api from '@/api'
import { MISTAKE_TYPES } from '@/utils/mistake'

// 틀린 이유를 고르면 바로 저장한다. 고른 것을 다시 누르면 지운다.
const props = defineProps({ resultId: { type: Number, required: true }, value: { type: String, default: '' } })
const emit = defineEmits(['saved', 'failed'])

const picked = ref(props.value)
const saving = ref(false)

async function pick(value) {
  const before = picked.value
  picked.value = value === before ? '' : value
  saving.value = true
  try {
    await api.patch(`/teacher/results/${props.resultId}`, { mistake_type: picked.value })
    emit('saved')
  } catch {
    picked.value = before
    emit('failed')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="types" role="group" aria-label="틀린 이유">
    <button
      v-for="t in MISTAKE_TYPES" :key="t.value" class="pick" :aria-pressed="picked === t.value"
      :disabled="saving" @click="pick(t.value)"
    >{{ t.label }}</button>
  </div>
</template>

<style scoped>
.types { display: flex; flex-wrap: wrap; gap: 6px; }
.types .pick { min-height: 44px; padding: 8px 12px; font-size: 14px; }
</style>
