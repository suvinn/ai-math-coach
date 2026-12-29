<script setup>
// 숙제 화면에서 숙제 알림을 켜는 칸. 켜고 나면 사라진다.
import { onMounted, ref } from 'vue'
import { usePush } from '@/composables/usePush'
import WdsButton from './WdsButton.vue'

const emit = defineEmits(['message'])
const { state, load, turnOn } = usePush()
const busy = ref(false)

const HELP = {
  off:     '새 숙제가 나오면 휴대폰으로 알려 드려요.',
  denied:  '숙제 알림이 막혀 있어요. 휴대폰 설정에서 MathCoach(또는 쓰는 브라우저)의 알림을 허용한 뒤 다시 열어 주세요.',
  install: '숙제 알림을 받으려면 사파리에서 홈 화면에 추가한 뒤, 그 아이콘으로 열어 주세요.',
  browser: '숙제 알림을 받으려면 크롬으로 열어 주세요.',
}

onMounted(load)

async function start() {
  busy.value = true
  try {
    if (await turnOn()) emit('message', '알림을 켰어요. 방금 온 알림을 확인해 주세요')
  } catch {
    emit('message', '알림을 켜지 못했어요. 잠시 뒤에 다시 눌러 주세요', 'negative', 'circle-exclamation')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section v-if="HELP[state]" class="push" aria-label="숙제 알림">
    <p>{{ HELP[state] }}</p>
    <WdsButton v-if="state === 'off'" variant="secondary" size="medium" :disabled="busy" @click="start">{{ busy ? '켜는 중…' : '숙제 알림 받기' }}</WdsButton>
  </section>
</template>

<style scoped>
.push { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; margin-bottom: 20px; padding: 14px 16px; border-radius: 12px; background: var(--fill-alternative); }
.push p { flex: 1 1 180px; margin: 0; font: var(--weight-regular) 14px/1.6 var(--font-sans); color: var(--label-alternative); word-break: keep-all; }
</style>
