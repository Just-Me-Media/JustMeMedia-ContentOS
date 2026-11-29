import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle2, Clock3, Loader2, RefreshCw, RotateCcw, Workflow } from 'lucide-react';
import { api } from '../lib/api';
import type { Job } from '../lib/types';
import { useToast } from '../components/Toast';

const LABELS: Record<string, string> = {
  feed_scan: 'Feed scan',
  research_story: 'Research story',
  draft_story: 'Draft story',
  quality_review: 'Quality review',
  image_generation: 'Image generation',
};

function statusLabel(status: Job['status']) {
  return status === 'running' ? 'Running' : status === 'queued' ? 'Waiting' : status === 'completed' ? 'Completed' : 'Failed';
}

function statusIcon(status: Job['status']) {
  if (status === 'running') return <Loader2 size={16} className="animate-spin text-brand-600" aria-hidden="true" />;
  if (status === 'completed') return <CheckCircle2 size={16} className="text-emerald-600" aria-hidden="true" />;
  if (status === 'failed') return <AlertCircle size={16} className="text-red-600" aria-hidden="true" />;
  return <Clock3 size={16} className="text-amber-600" aria-hidden="true" />;
}

export default function Jobs() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [filter, setFilter] = useState('active');
  const [loading, setLoading] = useState(true);
  const [retrying, setRetrying] = useState<number | null>(null);
  const { toast } = useToast();

  const load = useCallback(async () => {
    try {
      const rows = await api.getJobs('', 150);
      setJobs(rows);
    } catch {
      toast('Could not load automation jobs', 'error');
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 3000);
    return () => window.clearInterval(timer);
  }, [load]);

  const visible = useMemo(() => {
    if (filter === 'active') return jobs.filter((job) => job.status === 'queued' || job.status === 'running' || job.status === 'failed');
    return jobs.filter((job) => job.status === filter);
  }, [filter, jobs]);

  const retry = async (job: Job) => {
    setRetrying(job.id);
    try {
      await api.retryJob(job.id);
      toast(`Retry queued for ${LABELS[job.kind] || job.kind}`, 'success');
      await load();
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Could not retry job', 'error');
    } finally {
      setRetrying(null);
    }
  };

  const activeCount = jobs.filter((job) => job.status === 'queued' || job.status === 'running').length;
  const failedCount = jobs.filter((job) => job.status === 'failed').length;

  return (
    <main className="h-full overflow-y-auto p-8 bg-canvas animate-fade-up">
      <div className="max-w-6xl mx-auto">
        <header className="flex flex-wrap items-start justify-between gap-4 mb-6">
          <div>
            <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-widest text-brand-600 mb-2">
              <Workflow size={13} aria-hidden="true" /> Automation
            </div>
            <h1 className="page-title">Jobs</h1>
            <p className="text-sub text-sm mt-1">Watch research, drafting, review, and image work as it moves through the pipeline.</p>
          </div>
          <button type="button" className="btn-ghost" onClick={load} disabled={loading}>
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} aria-hidden="true" /> Refresh
          </button>
        </header>

        <section aria-label="Job summary" className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
          <div className="card p-4"><div className="text-2xl font-bold text-ink">{activeCount}</div><div className="text-[11px] text-faint mt-1">Active jobs</div></div>
          <div className="card p-4"><div className="text-2xl font-bold text-red-600">{failedCount}</div><div className="text-[11px] text-faint mt-1">Need attention</div></div>
          <div className="card p-4"><div className="text-2xl font-bold text-emerald-600">{jobs.filter((job) => job.status === 'completed').length}</div><div className="text-[11px] text-faint mt-1">Completed</div></div>
          <div className="card p-4"><div className="text-2xl font-bold text-ink">{jobs.length}</div><div className="text-[11px] text-faint mt-1">Recent jobs</div></div>
        </section>

        <div className="flex flex-wrap items-center gap-2 mb-4" role="group" aria-label="Filter jobs">
          {[
            ['active', 'Active & failed'],
            ['queued', 'Waiting'],
            ['running', 'Running'],
            ['failed', 'Failed'],
            ['completed', 'Completed'],
          ].map(([value, label]) => (
            <button key={value} type="button" onClick={() => setFilter(value)} className={`rounded-lg border px-3 py-2 text-[12px] font-medium transition-colors ${filter === value ? 'border-brand-500 bg-brand-50 text-brand-700' : 'border-edge bg-surface text-sub hover:bg-raised'}`} aria-pressed={filter === value}>
              {label}
            </button>
          ))}
        </div>

        <section className="card overflow-hidden" aria-live="polite">
          {loading ? (
            <div className="p-10 text-center text-sub"><Loader2 size={20} className="animate-spin mx-auto mb-2" />Loading automation jobs…</div>
          ) : visible.length === 0 ? (
            <div className="p-10 text-center"><Workflow size={24} className="mx-auto text-faint mb-2" /><p className="text-sm font-semibold text-ink">No jobs in this view</p><p className="text-[12px] text-sub mt-1">New feed scans and content stages will appear here automatically.</p></div>
          ) : (
            <div className="divide-y divide-edge">
              {visible.map((job) => (
                <article key={job.id} className="p-4 flex flex-wrap items-center gap-4 justify-between">
                  <div className="flex items-start gap-3 min-w-0">
                    <div className="mt-0.5">{statusIcon(job.status)}</div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-[13px] font-semibold text-ink">{LABELS[job.kind] || job.kind}</h2>
                        <span className="text-[10px] rounded-full border border-edge px-2 py-0.5 text-sub">{statusLabel(job.status)}</span>
                      </div>
                      <p className="text-[11px] text-faint mt-1">Job #{job.id} · Attempt {job.attempts}/{job.max_attempts} · {new Date(job.updated_at).toLocaleString()}</p>
                      {job.error && <p className="text-[12px] text-red-700 mt-2 max-w-2xl">{job.error}</p>}
                    </div>
                  </div>
                  {job.status === 'failed' && (
                    <button type="button" className="btn-ghost text-red-700" onClick={() => retry(job)} disabled={retrying === job.id}>
                      {retrying === job.id ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <RotateCcw size={14} aria-hidden="true" />}
                      Retry stage
                    </button>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
