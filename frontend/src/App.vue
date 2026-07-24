<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { RouterView } from 'vue-router'

import { apiFetch, getToken } from './api'
import AppShell from './components/AppShell.vue'
import type { RuntimeStatus } from './types'

const recoveryKey = ref(0)
let hiddenAt = 0
let recovering = false

async function recoverCurrentPage() {
  if (recovering || !getToken()) return
  recovering = true
  try {
    await apiFetch<RuntimeStatus>('/settings/runtime')
    recoveryKey.value += 1
  } catch {
    // Current views show a bounded request error and retain their retry action.
  } finally {
    recovering = false
  }
}

function handleVisibilityChange() {
  if (document.hidden) hiddenAt = Date.now()
  else {
    const shouldRecover = !hiddenAt || Date.now() - hiddenAt >= 30_000
    hiddenAt = 0
    if (shouldRecover) void recoverCurrentPage()
  }
}

function handleFocus() {
  if (hiddenAt && Date.now() - hiddenAt >= 30_000) {
    hiddenAt = 0
    void recoverCurrentPage()
  }
}

onMounted(() => {
  document.addEventListener('visibilitychange', handleVisibilityChange)
  window.addEventListener('focus', handleFocus)
  window.addEventListener('online', recoverCurrentPage)
})
onUnmounted(() => {
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  window.removeEventListener('focus', handleFocus)
  window.removeEventListener('online', recoverCurrentPage)
})
</script>

<template>
  <RouterView v-slot="{ Component, route }">
    <component :is="Component" v-if="route.meta.public" />
    <AppShell v-else>
      <component :is="Component" :key="`${route.fullPath}:${recoveryKey}`" />
    </AppShell>
  </RouterView>
</template>
