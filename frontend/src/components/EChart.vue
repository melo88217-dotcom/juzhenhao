<script setup lang="ts">
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { init, use, type ECharts, type EChartsCoreOption } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps<{ option: EChartsCoreOption; height?: string }>()
const element = ref<HTMLDivElement>()
use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

let chart: ECharts | null = null
let observer: ResizeObserver | null = null

function render() {
  if (!element.value) return
  if (!chart) chart = init(element.value)
  chart.setOption(props.option, true)
}

onMounted(async () => {
  await nextTick()
  render()
  observer = new ResizeObserver(() => chart?.resize())
  if (element.value) observer.observe(element.value)
})

watch(() => props.option, render, { deep: true })
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="element" class="chart" :style="{ height: height || '260px' }" />
</template>
