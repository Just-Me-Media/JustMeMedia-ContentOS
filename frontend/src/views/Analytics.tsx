import { useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, Clock, AlertTriangle, RefreshCw, ExternalLink, Sparkles, Layers } from 'lucide-react';
import { api } from '../lib/api';
import type { AnalyticsData } from '../lib/types';

function brandLabel(brand?: string) {
  return (brand || '').toLowerCase() === 'lexsort' ? 'LexSort' : 'JustMeMedia';
}

export default function Analytics() {
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await api.getAnalytics();
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load analytics');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const maxDaily = data
    ? Math.max(1, ...data.daily_activity.map((d) => Math.max(d.drafted, d.published)))
    : 1;

  return (
    <div className="h-full overflow-y-auto p-8 bg-canvas animate-fade-up">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-brand-50 border border-brand-200 flex items-center justify-center">
              <BarChart3 size={20} className="text-brand-600" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-ink">Analytics Dashboard</h1>
              <p className="text-[12px] text-sub">
                Content pipeline throughput, brand coverage, job reliability, and published output.
              </p>
            </div>
          </div>
          <button
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-lg border border-edge bg-surface px-3.5 py-2 text-[12px] font-semibold text-sub hover:text-ink hover:bg-raised transition-colors shadow-card"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            Refresh
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-[13px] text-red-700">
            {error}
          </div>
        )}

        {data && (
          <>
            {/* KPI Summary */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="card p-4">
                <div className="text-[11px] font-bold uppercase tracking-wider text-faint">Total Drafts</div>
                <div className="mt-1 text-2xl font-extrabold text-ink">{data.pipeline.total}</div>
                <div className="mt-1 text-[11px] text-sub">
                  {data.pipeline.draft} awaiting review · {data.pipeline.approved} approved
                </div>
              </div>
              <div className="card p-4">
                <div className="text-[11px] font-bold uppercase tracking-wider text-faint flex items-center gap-1.5">
                  <Clock size={12} className="text-brand-600" /> Scheduled Queue
                </div>
                <div className="mt-1 text-2xl font-extrabold text-ink">{data.pipeline.scheduled_upcoming}</div>
                <div className="mt-1 text-[11px] text-sub">
                  {data.pipeline.auto_publish_armed} armed for auto-publish
                </div>
              </div>
              <div className="card p-4">
                <div className="text-[11px] font-bold uppercase tracking-wider text-faint flex items-center gap-1.5">
                  <CheckCircle2 size={12} className="text-emerald-600" /> Published Live
                </div>
                <div className="mt-1 text-2xl font-extrabold text-emerald-700">{data.pipeline.published}</div>
                <div className="mt-1 text-[11px] text-sub">
                  {data.pipeline.failed > 0 ? `${data.pipeline.failed} failed publish` : 'Zero failed publishes'}
                </div>
              </div>
              <div className="card p-4">
                <div className="text-[11px] font-bold uppercase tracking-wider text-faint flex items-center gap-1.5">
                  <Sparkles size={12} className="text-amber-600" /> Job Reliability
                </div>
                <div className="mt-1 text-2xl font-extrabold text-ink">{data.jobs.success_rate}%</div>
                <div className="mt-1 text-[11px] text-sub">
                  {data.jobs.completed} completed · {data.jobs.failed} failed · {data.jobs.queued} queued
                </div>
              </div>
            </div>

            {/* 14-day Trend + Daily Schedule Status */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <section className="card p-5 lg:col-span-2">
                <div className="flex items-center justify-between mb-4">
                  <h2 className="text-[13px] font-bold text-ink">14-Day Drafting vs Publishing</h2>
                  <div className="flex items-center gap-4 text-[11px] text-sub">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-brand-500" /> Drafted
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" /> Published
                    </span>
                  </div>
                </div>
                <div className="h-44 flex items-end gap-2 pt-4">
                  {data.daily_activity.map((day) => {
                    const draftedH = Math.round((day.drafted / maxDaily) * 100);
                    const pubH = Math.round((day.published / maxDaily) * 100);
                    return (
                      <div key={day.date} className="flex-1 flex flex-col items-center gap-1.5 min-w-0">
                        <div className="w-full h-32 flex items-end justify-center gap-1">
                          <div
                            className="w-2.5 rounded-t bg-brand-500/85 transition-all"
                            style={{ height: `${Math.max(day.drafted ? 8 : 2, draftedH)}%` }}
                            title={`${day.date}: ${day.drafted} drafted`}
                          />
                          <div
                            className="w-2.5 rounded-t bg-emerald-500 transition-all"
                            style={{ height: `${Math.max(day.published ? 8 : 2, pubH)}%` }}
                            title={`${day.date}: ${day.published} published`}
                          />
                        </div>
                        <span className="text-[9px] text-faint font-mono truncate">{day.date.slice(5)}</span>
                      </div>
                    );
                  })}
                </div>
              </section>

              <section className="card p-5 space-y-4">
                <h2 className="text-[13px] font-bold text-ink flex items-center gap-2">
                  <Layers size={15} className="text-brand-600" /> Brand Coverage
                </h2>
                <div className="space-y-3">
                  {Object.entries(data.by_brand).map(([brand, stats]) => (
                    <div key={brand} className="rounded-lg border border-edge bg-surface p-3">
                      <div className="flex items-center justify-between text-[13px] font-semibold text-ink">
                        <span>{brandLabel(brand)}</span>
                        <span>{stats.total || 0} posts</span>
                      </div>
                      <div className="mt-1.5 flex items-center gap-3 text-[11px] text-sub">
                        <span>Draft: {stats.Draft || 0}</span>
                        <span>Approved: {stats.Approved || 0}</span>
                        <span className="text-emerald-700 font-medium">Published: {stats.Published || 0}</span>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="rounded-lg border border-edge bg-edge/20 p-3 text-[11px] text-sub space-y-1">
                  <div className="font-semibold text-ink">Daily Scan Schedule</div>
                  <div>
                    Status:{' '}
                    <span className={data.schedule.daily_scan_enabled ? 'text-emerald-700 font-semibold' : 'text-faint'}>
                      {data.schedule.daily_scan_enabled ? `Active at ${data.schedule.daily_scan_time}` : 'Paused'}
                    </span>
                  </div>
                  <div>Last auto scan: {data.schedule.last_auto_scan_date || 'Pending next run'}</div>
                </div>
              </section>
            </div>

            {/* Platform Breakdown + Source Quality */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <section className="card p-5">
                <h2 className="text-[13px] font-bold text-ink mb-4">Platform Breakdown</h2>
                {Object.keys(data.by_platform).length === 0 ? (
                  <p className="text-[12px] text-faint">No drafts recorded yet.</p>
                ) : (
                  <div className="space-y-3">
                    {Object.entries(data.by_platform).map(([platform, stats]) => {
                      const pct = data.pipeline.total ? Math.round(((stats.total || 0) / data.pipeline.total) * 100) : 0;
                      return (
                        <div key={platform}>
                          <div className="flex items-center justify-between text-[12px] mb-1">
                            <span className="font-semibold text-ink">{platform}</span>
                            <span className="text-sub">
                              {stats.total || 0} total ({stats.Published || 0} live · {stats.Approved || 0} approved)
                            </span>
                          </div>
                          <div className="h-2 rounded-full bg-edge overflow-hidden">
                            <div className="h-full bg-brand-500 rounded-full" style={{ width: `${Math.max(4, pct)}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className="card p-5">
                <h2 className="text-[13px] font-bold text-ink mb-4">Source Health & Quality</h2>
                {data.sources.length === 0 ? (
                  <p className="text-[12px] text-faint">Run a feed scan to collect source quality metrics.</p>
                ) : (
                  <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
                    {data.sources.map((src) => (
                      <div key={src.feed_url} className="rounded-lg border border-edge bg-surface px-3 py-2 text-[12px]">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-ink truncate" title={src.feed_url}>
                            {src.feed_url.replace(/^https?:\/\//, '')}
                          </span>
                          <span className="text-[11px] font-semibold text-brand-700 shrink-0">
                            {src.avg_quality !== null ? `Q ${src.avg_quality}/100` : 'No score'}
                          </span>
                        </div>
                        <div className="mt-1 flex items-center justify-between text-[11px] text-sub">
                          <span>{src.stories_seen} seen · {src.drafts_created} drafted</span>
                          {src.last_error && (
                            <span className="inline-flex items-center gap-1 text-amber-700 truncate max-w-[180px]" title={src.last_error}>
                              <AlertTriangle size={11} /> {src.last_error}
                            </span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>

            {/* Recent Published Posts */}
            <section className="card p-5">
              <h2 className="text-[13px] font-bold text-ink mb-3">Recent Published Posts</h2>
              {data.recent_published.length === 0 ? (
                <p className="text-[12px] text-faint">No published posts yet. Approve and schedule drafts in Queue or Calendar.</p>
              ) : (
                <div className="divide-y divide-edge">
                  {data.recent_published.map((item) => (
                    <div key={item.id} className="py-2.5 flex items-center justify-between gap-4 text-[12px]">
                      <div className="min-w-0">
                        <div className="font-semibold text-ink truncate">{item.title}</div>
                        <div className="text-[11px] text-sub">
                          {brandLabel(item.brand)} · {item.platform} · {item.published_at || 'Published'}
                        </div>
                      </div>
                      {item.live_url && (
                        <a
                          href={item.live_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-brand-600 hover:underline font-medium shrink-0"
                        >
                          View live <ExternalLink size={12} />
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
