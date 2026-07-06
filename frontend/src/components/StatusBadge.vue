<script setup lang="ts">
import type { JobStatus } from '../types'
import { statusMeta } from '../utils'

const props = defineProps<{ status: JobStatus }>()
</script>

<template>
  <span class="status-badge" :class="`tone-${statusMeta[props.status].tone}`">
    <i />{{ statusMeta[props.status].name }}
  </span>
</template>

