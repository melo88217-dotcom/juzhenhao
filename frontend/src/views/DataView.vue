<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { Download, Search } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'

import { apiFetch, authenticatedDownload } from '../api'
import EChart from '../components/EChart.vue'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import PlatformBadge from '../components/PlatformBadge.vue'
import type { Dashboard, Platform, Video } from '../types'
import { compactNumber, formatDate, platformMeta } from '../utils'

const videos = ref<Video[]>([])
const dashboard = ref<Dashboard | null>(null)
const platform = ref<Platform | ''>('')
const keyword = ref('')
const loading = ref(true)
const error = ref('')

const filtered = computed(() => videos.value.filter((video) => (!platform.value || video.platform === platform.value) && (!keyword.value || `${video.title}${video.account_name}`.includes(keyword.value))))

const shareOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'item', backgroundColor: '#0c1d2e', borderColor: '#244861', textStyle: { color: '#dbe9f5', fontSize: 10 } },
  legend: { bottom: 0, textStyle: { color: '#71869a', fontSize: 9 } },
  series: [{ type: 'pie', radius: ['50%', '72%'], center: ['50%', '43%'], padAngle: 3, itemStyle: { borderRadius: 5 }, label: { show: false }, data: dashboard.value?.platforms.map((item) => ({ name: platformMeta[item.platform].name, value: item.plays || 0, itemStyle: { color: platformMeta[item.platform].color } })) || [] }],
}))

const growthOption = computed<EChartsOption>(() => ({
  grid: { left: 45, right: 15, top: 16, bottom: 26 },
  tooltip: { trigger: 'axis', backgroundColor: '#0c1d2e', borderColor: '#244861', textStyle: { color: '#dbe9f5', fontSize: 10 } },
  xAxis: { type: 'category', data: dashboard.value?.trend.map((item) => item.date.slice(5)) || [], boundaryGap: false, axisLine: { lineStyle: { color: '#294158' } }, axisLabel: { color: '#637b90', fontSize: 8 } },
  yAxis: { type: 'value', splitLine: { lineStyle: { color: 'rgba(75,112,143,.16)' } }, axisLabel: { color: '#597087', fontSize: 8, formatter: (v: number) => compactNumber(v) } },
  series: [{ name: '播放量', type: 'line', smooth: true, showSymbol: false, data: dashboard.value?.trend.map((item) => item.plays || 0) || [], lineStyle: { color: '#2f91f2', width: 2 }, areaStyle: { color: 'rgba(47,145,242,.12)' } }],
}))

onMounted(async () => {
  try { ;[videos.value, dashboard.value] = await Promise.all([apiFetch<Video[]>('/videos?limit=500'), apiFetch<Dashboard>('/dashboard?days=30')]) }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '加载失败' }
  finally { loading.value = false }
})

</script>

<template>
  <PageHeading title="历史数据" description="账号和视频历史指标仅供查看；当前系统只监控评论与私信">
    <button class="button primary" @click="authenticatedDownload('/data/export.xlsx', '致雅传媒矩阵数据.xlsx')"><Download :size="14" /> 导出 Excel</button>
  </PageHeading>
  <div v-if="error" class="error-banner">{{ error }}</div><div v-if="loading" class="loading">正在加载数据</div>
  <template v-else>
    <section class="data-overview"><Panel title="近30日播放趋势" subtitle="每日账号快照聚合"><EChart :option="growthOption" height="210px" /></Panel><Panel title="平台播放占比" subtitle="不同平台统计口径不直接等同"><EChart :option="shareOption" height="210px" /></Panel></section>
    <Panel title="历史已发布视频数据" :subtitle="`当前筛选 ${filtered.length} 条作品；已停止视频数据监控`" flush>
      <div class="toolbar data-toolbar"><div class="search-box"><Search :size="14" /><input v-model="keyword" class="input" placeholder="搜索标题或账号" /></div><select v-model="platform" class="select"><option value="">全部平台</option><option v-for="(meta, key) in platformMeta" :key="key" :value="key">{{ meta.name }}</option></select><div class="toolbar-spacer" /><span class="tag">仅展示已发布作品</span><span class="tag">暂无数据 ≠ 0</span></div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>作品标题</th><th>平台</th><th>账号</th><th>发布时间</th><th>播放</th><th>点赞</th><th>评论</th><th>分享</th><th>最后更新</th></tr></thead><tbody><tr v-for="video in filtered" :key="video.id"><td><span class="table-title">{{ video.title }}</span><span class="table-subtitle">ID {{ video.id.slice(0, 8) }}</span></td><td><PlatformBadge v-if="video.platform" :platform="video.platform" /></td><td>{{ video.account_name }}</td><td>{{ formatDate(video.published_at) }}</td><td>{{ compactNumber(video.plays) }}</td><td>{{ compactNumber(video.likes) }}</td><td>{{ compactNumber(video.comments) }}</td><td>{{ compactNumber(video.shares) }}</td><td>{{ formatDate(video.last_synced_at) }}</td></tr></tbody></table></div>
    </Panel>
  </template>
</template>

<style scoped>
.data-overview { display: grid; grid-template-columns: 1.5fr .7fr; gap: 10px; margin-bottom: 10px; }.data-toolbar { margin: 0; padding: 11px 13px; border-bottom: 1px solid var(--border); }.search-box { position: relative; }.search-box svg { position: absolute; z-index: 1; left: 10px; top: 11px; color: #60778c; }.search-box .input { padding-left: 31px; }
.data-table { min-width: 1320px; table-layout: fixed; }
.data-table th:first-child, .data-table td:first-child { width: 440px; max-width: 440px; }
.data-table th:nth-child(2), .data-table td:nth-child(2) { width: 88px; }
.data-table th:nth-child(3), .data-table td:nth-child(3) { width: 110px; }
.data-table th:nth-child(4), .data-table td:nth-child(4), .data-table th:nth-child(9), .data-table td:nth-child(9) { width: 105px; }
.data-table th:nth-child(n+5):nth-child(-n+8), .data-table td:nth-child(n+5):nth-child(-n+8) { width: 76px; }
.data-table th:last-child, .data-table td:last-child { width: 82px; }
.data-table td:first-child .table-title { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
