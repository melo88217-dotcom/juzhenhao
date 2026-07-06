<script setup lang="ts">
import type { Platform } from '../types'
import { platformMeta } from '../utils'

const props = defineProps<{ platform: Platform; compact?: boolean }>()
</script>

<template>
  <span class="platform-badge" :title="platformMeta[props.platform].name">
    <i :style="{ background: platformMeta[props.platform].color }">{{ platformMeta[props.platform].short }}</i>
    <span v-if="!compact">{{ platformMeta[props.platform].name }}</span>
  </span>
</template>

