<script setup>
import Logo from './Logo.vue'
import Toast from './Toast.vue'

// 로그인과 회원가입 화면의 틀
defineProps({ toast: { type: Object, default: null } })
</script>

<template>
  <div class="auth-shell">
    <main class="auth-card">
      <Logo :size="32" />
      <slot />
    </main>
    <Toast :toast="toast" />
  </div>
</template>
