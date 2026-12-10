export interface Draft {
  id: number;
  title: string;
  body: string;
  body_html?: string;
  platform: string;
  brand?: string;
  status: 'Draft' | 'Approved' | 'Published' | 'Failed';
  image_prompt?: string;
  source_url?: string;
  media_url?: string;
  tags?: string;
  scheduled_for?: string;
  auto_publish?: number;
  post_id?: string;
  publish_error?: string;
  created_at?: string;
  updated_at?: string;
  live_url?: string;
  verification_report?: string;
}

export interface VerifiedFact {
  claim: string;
  verdict: string;
  corrected: string;
  evidence: string;
  note: string;
}

export interface VerificationReport {
  ok: boolean;
  checked: number;
  facts: VerifiedFact[];
  corrected: VerifiedFact[];
  error: string;
  verified_at: string;
}

export interface SourceItem {
  title: string;
  url: string;
  snippet: string;
}

export interface Job {
  id: number;
  kind: string;
  dedupe_key: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  payload: Record<string, unknown>;
  result_json: string;
  attempts: number;
  max_attempts: number;
  available_at: string;
  locked_at: string;
  started_at: string;
  completed_at: string;
  error: string;
  created_at: string;
  updated_at: string;
}
export interface DashboardStats {
  total: number;
  active: number;
  published: number;
  scheduled: number;
  rejected: number;
  recent_7days: number;
  platform_breakdown: Record<string, number>;
  tag_counts: Record<string, number>;
}

export interface ActivityItem {
  action: string;
  entity_type: string;
  entity_id: number;
  details: string;
  created_at: string;
}

export interface Template {
  id: number;
  name: string;
  platform: string;
  title_template: string;
  body_template: string;
  image_prompt_template: string;
  tags: string;
}

export interface ImageResult {
  ok: boolean;
  filename?: string;
  b64?: string;
  image_url?: string;
  error?: string;
}

export interface GithubRepo {
  full_name: string;
  url: string;
  description: string;
  stars: number;
  language: string;
}

export interface SourceHealth {
  feed_url: string;
  label: string;
  category: string;
  enabled: number;
  stories_seen: number;
  stories_filtered: number;
  stories_deduped: number;
  research_jobs: number;
  drafts_created: number;
  quality_total: number;
  quality_count: number;
  last_scan_at: string;
  last_success_at: string;
  last_error: string;
}

export interface ScheduleConfig {
  daily_scan_enabled: boolean;
  daily_scan_time: string;
  brands: string[];
  platforms: string[];
  limit_per_feed: number;
  last_auto_scan_date: string;
  updated_at: string;
}

export interface AnalyticsData {
  pipeline: {
    total: number;
    draft: number;
    approved: number;
    published: number;
    failed: number;
    scheduled_upcoming: number;
    auto_publish_armed: number;
  };
  by_platform: Record<string, Record<string, number>>;
  by_brand: Record<string, Record<string, number>>;
  jobs: {
    queued: number;
    running: number;
    completed: number;
    failed: number;
    total: number;
    success_rate: number;
    by_kind: Record<string, Record<string, number>>;
  };
  sources: Array<{
    feed_url: string;
    stories_seen: number;
    drafts_created: number;
    avg_quality: number | null;
    last_scan_at: string;
    last_error: string;
  }>;
  recent_published: Array<{
    id: number;
    title: string;
    platform: string;
    brand: string;
    live_url: string;
    published_at: string;
    views: number;
    engagements: number;
  }>;
  daily_activity: Array<{ date: string; drafted: number; published: number }>;
  schedule: ScheduleConfig;
}

export interface CompetitorFeed {
  id: number;
  name: string;
  feed_url: string;
  brand: string;
  category: string;
  enabled: number;
  last_checked: string;
  last_error: string;
  created_at: string;
}

export interface CompetitorItem {
  id: number;
  feed_id: number;
  feed_name: string;
  brand: string;
  category: string;
  title: string;
  url: string;
  summary: string;
  published_at: string;
  topic_overlap: number;
  gap_score: number;
  dismissed: number;
  created_at: string;
}
export interface WatchlistItem {
  id: number;
  url: string;
  label: string;
  category: string;
  enabled: number;
  last_checked: string;
  last_error: string;
}
