<script setup>
import WdsIcon from './WdsIcon.vue'

defineProps({ size: { type: Number, default: 26 } })
</script>

<template>
  <span class="logo">
    <span class="logo-mark" :style="{ width: `${size}px`, height: `${size}px` }">
      <WdsIcon name="graduation" :size="Math.round(size * 0.62)" color="#fff" />
    </span>
    <span class="logo-name" :style="{ fontSize: `${Math.round(size * 0.72)}px` }">MathCoach</span>
  </span>
</template>

<style scoped>
.logo { display: inline-flex; align-items: center; gap: 8px; }
.logo-mark { display: flex; align-items: center; justify-content: center; border-radius: 8px; background: var(--accent); }
.logo-name { font-family: var(--font-sans); font-weight: var(--weight-bold); line-height: 1; letter-spacing: -0.01em; }
</style>
