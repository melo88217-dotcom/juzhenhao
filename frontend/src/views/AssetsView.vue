<script setup lang="ts">
import { FileVideo2, Plus, Trash2, UploadCloud, X } from '@lucide/vue'
import { onMounted, ref } from 'vue'

import { apiFetch, getStoredUser } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import type { Asset } from '../types'
import { fileSize, formatDate } from '../utils'

const assets = ref<Asset[]>([])
const loading = ref(true)
const uploading = ref(false)
const showUpload = ref(false)
const error = ref('')
const title = ref('')
const description = ref('')
const video = ref<File | null>(null)
const cover = ref<File | null>(null)
const currentUser = getStoredUser()
const deletingAsset = ref<Asset | null>(null)
const deleting = ref(false)
const message = ref('')
const canDelete = currentUser?.role === 'super_admin' || currentUser?.role === 'manager'

async function load() {
  loading.value = true
  try { assets.value = await apiFetch<Asset[]>('/assets') }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '加载失败' }
  finally { loading.value = false }
}

function selectFile(event: Event, kind: 'video' | 'cover') {
  const file = (event.target as HTMLInputElement).files?.[0] || null
  if (kind === 'video') video.value = file
  else cover.value = file
}

async function upload() {
  if (!video.value) return
  uploading.value = true
  error.value = ''
  const body = new FormData()
  body.append('title', title.value)
  body.append('description', description.value)
  body.append('video', video.value)
  if (cover.value) body.append('cover', cover.value)
  try {
    await apiFetch('/assets', { method: 'POST', body })
    showUpload.value = false
    title.value = ''; description.value = ''; video.value = null; cover.value = null
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '上传失败' }
  finally { uploading.value = false }
}

async function deleteAsset() {
  if (!deletingAsset.value) return
  deleting.value = true
  error.value = ''
  message.value = ''
  const asset = deletingAsset.value
  try {
    await apiFetch(`/assets/${asset.id}`, { method: 'DELETE' })
    assets.value = assets.value.filter(item => item.id !== asset.id)
    deletingAsset.value = null
    message.value = `已删除素材「${asset.title}」`
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '删除失败'
    deletingAsset.value = null
  } finally { deleting.value = false }
}

onMounted(load)
</script>

<template>
  <PageHeading title="素材管理" description="短视频与封面统一保存在公司局域网存储中">
    <button class="button primary" @click="showUpload = true"><Plus :size="14" /> 上传素材</button>
  </PageHeading>
  <div v-if="error" class="error-banner">{{ error }}</div>
  <div v-if="message" class="success-banner">{{ message }}</div>
  <Panel title="视频素材库" :subtitle="`共 ${assets.length} 条素材`" flush>
    <div v-if="loading" class="loading">正在读取素材</div>
    <div v-else-if="!assets.length" class="empty-state"><FileVideo2 :size="30" /><strong>还没有视频素材</strong><span>上传第一条短视频，开始创建矩阵发布任务</span></div>
    <div v-else class="asset-grid">
      <article v-for="asset in assets" :key="asset.id" class="asset-card">
        <div class="asset-cover"><FileVideo2 :size="31" /><span>{{ asset.duration_seconds ? `${asset.duration_seconds}s` : '短视频' }}</span></div>
        <div class="asset-copy"><strong>{{ asset.title }}</strong><p>{{ asset.description || '未填写素材说明' }}</p><footer><span>{{ fileSize(asset.file_size) }}</span><span>{{ formatDate(asset.created_at) }}</span></footer></div>
        <div class="asset-actions">
          <RouterLink class="button small" :to="{ path: '/publish', query: { asset: asset.id } }">创建发布</RouterLink>
          <button v-if="canDelete" class="button danger small" title="删除素材" @click="deletingAsset = asset"><Trash2 :size="12" /> 删除</button>
        </div>
      </article>
    </div>
  </Panel>

  <div v-if="showUpload" class="modal-backdrop" @click.self="showUpload = false">
    <section class="modal">
      <header class="modal-header"><h2>上传视频素材</h2><button class="icon-button" @click="showUpload = false"><X :size="18" /></button></header>
      <div class="modal-body form-grid">
        <div class="field span-2"><label>素材名称</label><input v-model="title" class="input" placeholder="用于内部识别，不会自动成为平台标题" /></div>
        <div class="field span-2"><label>统一文案</label><textarea v-model="description" class="textarea" placeholder="可在创建发布任务时按平台覆盖" /></div>
        <label class="file-picker span-2"><UploadCloud :size="25" /><strong>{{ video?.name || '选择视频文件' }}</strong><span>支持 MP4、MOV、M4V、WEBM，最大 2GB</span><input type="file" accept="video/mp4,video/quicktime,video/webm" @change="selectFile($event, 'video')" /></label>
        <label class="file-picker span-2 compact"><strong>{{ cover?.name || '可选：上传自定义封面' }}</strong><span>JPG、PNG 或 WEBP</span><input type="file" accept="image/jpeg,image/png,image/webp" @change="selectFile($event, 'cover')" /></label>
      </div>
      <footer class="modal-footer"><button class="button" @click="showUpload = false">取消</button><button class="button primary" :disabled="uploading || !title || !video" @click="upload">{{ uploading ? '上传中…' : '保存素材' }}</button></footer>
    </section>
  </div>

  <div v-if="deletingAsset" class="modal-backdrop" @click.self="!deleting && (deletingAsset = null)">
    <section class="modal confirm-modal" role="alertdialog" aria-modal="true" aria-labelledby="delete-asset-title">
      <header class="modal-header"><h2 id="delete-asset-title">删除素材</h2><button class="icon-button" aria-label="关闭" :disabled="deleting" @click="deletingAsset = null"><X :size="18" /></button></header>
      <div class="modal-body delete-confirmation"><span class="delete-icon"><Trash2 :size="20" /></span><div><strong>确定删除「{{ deletingAsset.title }}」？</strong><p>视频文件和封面会从局域网存储中永久删除，此操作无法撤销。已被发布任务引用的素材不能删除。</p></div></div>
      <footer class="modal-footer"><button class="button" :disabled="deleting" @click="deletingAsset = null">取消</button><button class="button danger" :disabled="deleting" @click="deleteAsset">{{ deleting ? '删除中…' : '确认删除' }}</button></footer>
    </section>
  </div>
</template>

<style scoped>
.asset-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 11px; padding: 13px; }.asset-card { display: grid; grid-template-columns: 105px 1fr auto; align-items: center; gap: 12px; min-width: 0; padding: 10px; border: 1px solid var(--border); border-radius: 9px; background: rgba(8, 24, 39, .6); }.asset-cover { position: relative; height: 66px; display: grid; place-items: center; border-radius: 7px; color: #4d9be0; background: radial-gradient(circle at 70% 25%, #1c5a87, #0b253b 52%, #091925); }.asset-cover span { position: absolute; right: 5px; bottom: 5px; padding: 2px 4px; border-radius: 3px; color: #b7c9d9; background: rgba(3,10,16,.7); font-size: 7px; }.asset-copy { min-width: 0; }.asset-copy strong { display: block; overflow: hidden; color: #dce8f2; font-size: 11px; white-space: nowrap; text-overflow: ellipsis; }.asset-copy p { height: 28px; overflow: hidden; margin: 6px 0; color: #6f8497; font-size: 9px; line-height: 1.6; }.asset-copy footer { display: flex; gap: 10px; color: #526a7f; font-size: 8px; }.file-picker { min-height: 112px; display: grid; place-content: center; justify-items: center; gap: 7px; border: 1px dashed #315674; border-radius: 8px; color: #6f90a8; background: rgba(7, 23, 37, .65); cursor: pointer; }.file-picker:hover { border-color: #3c83b8; }.file-picker strong { color: #bacbda; font-size: 11px; }.file-picker span { font-size: 9px; }.file-picker input { display: none; }.file-picker.compact { min-height: 68px; }
.asset-actions { display: flex; flex-direction: column; gap: 6px; }.confirm-modal { width: min(480px, 100%); }.delete-confirmation { display: flex; align-items: flex-start; gap: 13px; }.delete-confirmation strong { color: #f4f8fc; font-size: 12px; }.delete-confirmation p { margin: 7px 0 0; color: var(--muted); font-size: 10px; line-height: 1.6; }.delete-icon { flex: 0 0 38px; height: 38px; display: grid; place-items: center; border-radius: 9px; color: var(--danger); background: rgba(255, 94, 104, .1); }
@media (max-width: 1400px) { .asset-grid { grid-template-columns: repeat(2, 1fr); } }
</style>
