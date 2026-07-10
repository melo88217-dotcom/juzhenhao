export type Platform = 'douyin' | 'wechat_channels' | 'xiaohongshu' | 'kuaishou'
export type HealthStatus = 'healthy' | 'warning' | 'offline'
export type JobStatus = 'pending' | 'running' | 'waiting_confirmation' | 'published' | 'partial_success' | 'failed' | 'cancelled'

export interface User {
  id: string
  username: string
  display_name: string
  role: 'super_admin' | 'manager' | 'operator' | 'viewer'
}

export interface MetricPoint {
  date: string
  followers: number | null
  plays: number | null
  likes: number | null
  comments: number | null
  published_count: number | null
  scopes: Record<string, string>
}

export interface Account {
  id: string
  platform: Platform
  handle: string
  display_name: string
  avatar_url: string | null
  group_name: string
  project_name: string
  owner_name: string
  executor_id: string | null
  executor_name: string | null
  executor_status: 'online' | 'offline' | 'unbound'
  tags: string[]
  health_status: HealthStatus
  login_valid: boolean
  consecutive_failures: number
  last_synced_at: string | null
  archived: boolean
  archived_at: string | null
  latest_metrics: MetricPoint | null
}

export interface Asset {
  id: string
  title: string
  description: string
  video_path: string
  cover_path: string | null
  file_size: number
  duration_seconds: number | null
  created_at: string
}

export interface PublishJob {
  id: string
  account_id: string
  account_name: string | null
  platform: Platform | null
  status: JobStatus
  progress: number
  platform_url: string | null
  error_message: string | null
  requires_human_reason: string | null
}

export interface PublishTask {
  id: string
  name: string
  asset_id: string
  status: JobStatus
  scheduled_at: string | null
  created_at: string
  asset: Asset
  jobs: PublishJob[]
}

export interface Video {
  id: string
  account_id: string
  account_name: string | null
  platform: Platform | null
  title: string
  published_at: string
  plays: number | null
  likes: number | null
  comments: number | null
  shares: number | null
  is_published: boolean
  last_synced_at: string | null
  platform_url: string | null
}

export interface Dashboard {
  stats: Array<{ key: string; label: string; value: number | null; delta: number | null; format: string; updated_at: string | null }>
  platforms: Array<{ platform: Platform; accounts: number; followers: number | null; plays: number | null; video_plays: number | null; image_plays: number | null; likes: number | null; comments: number | null }>
  trend: MetricPoint[]
  calendar: Array<{ date: string; count: number; completed: number; failed: number }>
  recent_tasks: PublishTask[]
  account_health: Account[]
}

export interface Executor {
  id: string
  name: string
  enabled: boolean
  hostname: string
  version: string
  status: string
  capabilities: string[]
  last_heartbeat_at: string | null
  created_at: string
}

export interface ExecutorCommand {
  id: string
  executor_id: string | null
  executor_name: string | null
  account_id: string | null
  account_name: string | null
  publish_job_id: string | null
  kind: string
  status: string
  payload: Record<string, unknown>
  result: Record<string, unknown>
  error_message: string | null
  requires_human_reason: string | null
  created_at: string
  claimed_at: string | null
  completed_at: string | null
}

export interface CollectionSchedule {
  enabled: boolean
  timezone: string
  times: string[]
  next_run_at: string | null
  updated_at: string
}

export interface RuntimeStatus {
  app_env: string
  data_mode: 'real' | 'demo' | 'mixed'
  seed_demo_data: boolean
}

export type InteractionType = 'direct_message' | 'comment' | 'comment_reply'

export interface Interaction {
  id: string
  account_id: string
  account_name: string | null
  platform: Platform | null
  platform_message_id: string
  interaction_type: InteractionType
  sender_name: string
  sender_avatar_url: string | null
  content: string
  subject_title: string | null
  platform_url: string | null
  occurred_at: string
  collected_at: string
  is_read: boolean
}

export interface InteractionSummary {
  unread: number
  total: number
}
