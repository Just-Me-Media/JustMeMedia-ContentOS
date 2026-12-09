import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  CalendarDays, ChevronLeft, ChevronRight, CheckCircle2, Clock,
  Send, X, ExternalLink, Wand2, AlertCircle
} from 'lucide-react';
import { api } from '../lib/api';
import type { Draft } from '../lib/types';
import { useToast } from '../components/Toast';

const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
const DOW = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];

function parseScheduledParts(raw?: string): { date: string; time: string } {
  if (!raw) return { date: '', time: '' };
  const normalized = raw.trim().replace('T', ' ');
  const [date = '', time = ''] = normalized.split(' ');
  return { date, time: time.slice(0, 5) };
}

function toDatetimeLocal(raw?: string): string {
  const { date, time } = parseScheduledParts(raw);
  if (!date) return '';
  return `${date}T${time || '09:00'}`;
}

function statusPillClasses(status: Draft['status']): string {
  switch (status) {
    case 'Published':
      return 'bg-emerald-50 text-emerald-700 border-emerald-200';
    case 'Approved':
      return 'bg-brand-50 text-brand-700 border-brand-200';
    case 'Failed':
      return 'bg-red-50 text-red-700 border-red-200';
    default:
      return 'bg-amber-50 text-amber-800 border-amber-200';
  }
}

function brandBadge(brand?: string): string {
  return (brand || '').toLowerCase() === 'lexsort' ? 'LS' : 'JMM';
}

export default function Calendar() {
  const [viewDate, setViewDate] = useState(new Date());
  const [mode, setMode] = useState<'month' | 'week'>('month');
  const [brandFilter, setBrandFilter] = useState<'all' | 'justmemedia' | 'lexsort'>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | Draft['status']>('all');
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [selected, setSelected] = useState<Draft | null>(null);
  const [scheduleInput, setScheduleInput] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const { toast } = useToast();

  const loadDrafts = () => {
    api.getDrafts().then((rows) => {
      setDrafts(rows);
      if (selected) {
        const refreshed = rows.find((r) => r.id === selected.id) || null;
        setSelected(refreshed);
      }
    }).catch(() => {});
  };

  useEffect(() => {
    loadDrafts();
  }, []);

  const filtered = useMemo(() => {
    return drafts.filter((d) => {
      const b = (d.brand || 'justmemedia').toLowerCase();
      if (brandFilter !== 'all' && b !== brandFilter) return false;
      if (statusFilter !== 'all' && d.status !== statusFilter) return false;
      return true;
    });
  }, [drafts, brandFilter, statusFilter]);

  const scheduled = useMemo(() => filtered.filter((d) => Boolean(d.scheduled_for)), [filtered]);
  const unscheduled = useMemo(
    () => filtered.filter((d) => !d.scheduled_for && (d.status === 'Draft' || d.status === 'Approved')),
    [filtered]
  );

  const year = viewDate.getFullYear();
  const month = viewDate.getMonth();
  const todayStr = new Date().toDateString();

  const cells = useMemo(() => {
    const map = new Map<string, Draft[]>();
    for (const d of scheduled) {
      const { date } = parseScheduledParts(d.scheduled_for);
      if (!date) continue;
      const list = map.get(date) || [];
      list.push(d);
      map.set(date, list);
    }

    if (mode === 'week') {
      const start = new Date(viewDate);
      start.setDate(viewDate.getDate() - viewDate.getDay());
      return Array.from({ length: 7 }, (_, idx) => {
        const dt = new Date(start);
        dt.setDate(start.getDate() + idx);
        const key = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
        return {
          day: dt.getDate(),
          label: `${DOW[dt.getDay()]} ${dt.getMonth() + 1}/${dt.getDate()}`,
          today: dt.toDateString() === todayStr,
          posts: (map.get(key) || []).sort((a, b) => (a.scheduled_for || '').localeCompare(b.scheduled_for || '')),
        };
      });
    }

    const first = new Date(year, month, 1);
    const startDow = first.getDay();
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const list: Array<{ day: number | null; label?: string; today: boolean; posts: Draft[] }> = [];
    for (let i = 0; i < startDow; i++) list.push({ day: null, today: false, posts: [] });
    for (let d = 1; d <= daysInMonth; d++) {
      const dt = new Date(year, month, d);
      const key = `${year}-${String(month + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
      list.push({
        day: d,
        today: dt.toDateString() === todayStr,
        posts: (map.get(key) || []).sort((a, b) => (a.scheduled_for || '').localeCompare(b.scheduled_for || '')),
      });
    }
    return list;
  }, [scheduled, viewDate, year, month, mode, todayStr]);

  const openInspector = (d: Draft) => {
    setSelected(d);
    setScheduleInput(toDatetimeLocal(d.scheduled_for) || `${new Date().toISOString().slice(0, 10)}T09:00`);
  };

  const handleStep = (dir: -1 | 1) => {
    if (mode === 'week') {
      const next = new Date(viewDate);
      next.setDate(viewDate.getDate() + dir * 7);
      setViewDate(next);
    } else {
      setViewDate(new Date(year, month + dir, 1));
    }
  };

  const handleSaveSchedule = async () => {
    if (!selected || !scheduleInput) return;
    setBusy(true);
    try {
      const formatted = scheduleInput.replace('T', ' ');
      await api.scheduleDraft(selected.id, formatted);
      toast('Schedule updated & auto-publish armed (requires Approved status)', 'success');
      loadDrafts();
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Failed to schedule draft', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      await api.approveDraft(selected.id);
      toast('Draft approved for publishing', 'success');
      loadDrafts();
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Approval failed', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handlePublishNow = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const res = await api.publishDraft(selected.id);
      if (res.ok) {
        toast('Published live!', 'success');
      } else {
        toast(res.error || 'Publish failed', 'error');
      }
      loadDrafts();
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Publish failed', 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto p-8 bg-canvas animate-fade-up">
      <div className="max-w-7xl mx-auto">
        <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-brand-50 border border-brand-200 flex items-center justify-center">
              <CalendarDays size={20} className="text-brand-600" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-ink">{MONTHS[month]} {year}</h1>
              <p className="text-[12px] text-sub">
                {scheduled.length} scheduled · {unscheduled.length} unscheduled drafts ready to place
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={brandFilter}
              onChange={(e) => setBrandFilter(e.target.value as any)}
              className="rounded-lg border border-edge bg-surface px-3 py-2 text-[12px] font-semibold text-ink"
            >
              <option value="all">All Brands</option>
              <option value="justmemedia">JustMeMedia</option>
              <option value="lexsort">LexSort</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as any)}
              className="rounded-lg border border-edge bg-surface px-3 py-2 text-[12px] font-semibold text-ink"
            >
              <option value="all">All Statuses</option>
              <option value="Draft">Draft</option>
              <option value="Approved">Approved</option>
              <option value="Published">Published</option>
              <option value="Failed">Failed</option>
            </select>

            <div className="inline-flex rounded-lg border border-edge bg-surface p-0.5">
              {(['month', 'week'] as const).map((m) => (
                <button
                  key={m}
                  onClick={() => setMode(m)}
                  className={`px-3 py-1.5 rounded-md text-[12px] font-semibold capitalize ${
                    mode === m ? 'bg-brand-500 text-white' : 'text-sub hover:text-ink'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1">
              <button
                onClick={() => handleStep(-1)}
                className="p-2 rounded-lg border border-edge bg-surface text-sub hover:text-ink hover:bg-raised transition-colors shadow-card"
              >
                <ChevronLeft size={16} />
              </button>
              <button
                onClick={() => setViewDate(new Date())}
                className="px-3.5 py-2 rounded-lg border border-edge bg-surface text-[12px] font-semibold text-sub hover:text-ink hover:bg-raised transition-colors shadow-card"
              >
                Today
              </button>
              <button
                onClick={() => handleStep(1)}
                className="p-2 rounded-lg border border-edge bg-surface text-sub hover:text-ink hover:bg-raised transition-colors shadow-card"
              >
                <ChevronRight size={16} />
              </button>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
          <div className="xl:col-span-3">
            <div className="grid grid-cols-7 gap-2 mb-2 text-center text-[10px] font-bold text-faint uppercase tracking-widest">
              {DOW.map((d) => <div key={d} className="py-2">{d}</div>)}
            </div>

            <div className="grid grid-cols-7 gap-2">
              {cells.map((cell, i) => (
                <div
                  key={i}
                  className={`${mode === 'week' ? 'min-h-[260px]' : 'min-h-[115px]'} rounded-xl border p-2.5 transition-all ${
                    cell.day === null
                      ? 'border-transparent'
                      : cell.today
                      ? 'border-brand-500 bg-brand-50/50 shadow-glow'
                      : 'border-edge bg-surface hover:border-edgehover shadow-card'
                  }`}
                >
                  {cell.day !== null && (
                    <>
                      <div className={`text-[12px] font-bold mb-1.5 ${cell.today ? 'text-brand-600' : 'text-sub'}`}>
                        {cell.label || cell.day}
                      </div>
                      <div className="space-y-1">
                        {cell.posts.map((p) => {
                          const { time } = parseScheduledParts(p.scheduled_for);
                          return (
                            <button
                              key={p.id}
                              type="button"
                              onClick={() => openInspector(p)}
                              className={`w-full text-left text-[10px] font-semibold rounded-md px-2 py-1 border truncate transition-opacity hover:opacity-85 ${statusPillClasses(p.status)}`}
                              title={`${p.title} (${p.platform} · ${p.status})`}
                            >
                              <span className="font-mono mr-1 opacity-75">[{brandBadge(p.brand)}]</span>
                              {time ? `${time} ` : ''}{p.title}
                            </button>
                          );
                        })}
                      </div>
                    </>
                  )}
                </div>
              ))}
            </div>

            <div className="mt-5 flex flex-wrap items-center gap-5 text-[12px] text-sub">
              <span className="flex items-center gap-1.5">
                <span className="w-3 h-3 rounded bg-amber-100 border border-amber-300" /> Draft (needs approval)
              </span>
              <span className="flex items-center gap-1.5">
                <span className="w-3 h-3 rounded bg-brand-50 border border-brand-300" /> Approved &amp; Armed
              </span>
              <span className="flex items-center gap-1.5">
                <span className="w-3 h-3 rounded bg-emerald-100 border border-emerald-300" /> Published
              </span>
              <span className="flex items-center gap-1.5">
                <span className="w-3 h-3 rounded bg-red-100 border border-red-300" /> Failed
              </span>
            </div>
          </div>

          {/* Unscheduled Ready-to-Place Sidebar */}
          <aside className="card p-4 h-fit">
            <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint mb-3 flex items-center gap-2">
              <Clock size={14} /> Unscheduled Drafts ({unscheduled.length})
            </h2>
            {unscheduled.length === 0 ? (
              <p className="text-[12px] text-sub">All active drafts have a scheduled slot.</p>
            ) : (
              <div className="space-y-2 max-h-[540px] overflow-y-auto pr-1">
                {unscheduled.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => openInspector(d)}
                    className="w-full text-left rounded-lg border border-edge bg-surface p-2.5 hover:border-brand-400 transition-colors"
                  >
                    <div className="flex items-center justify-between gap-2 text-[10px] font-bold mb-1">
                      <span className="text-brand-700">{brandBadge(d.brand)} · {d.platform}</span>
                      <span className={`px-1.5 py-0.5 rounded border ${statusPillClasses(d.status)}`}>{d.status}</span>
                    </div>
                    <div className="text-[12px] font-semibold text-ink line-clamp-2">{d.title}</div>
                  </button>
                ))}
              </div>
            )}
          </aside>
        </div>

        {/* Post Inspector & Scheduler Modal */}
        {selected && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-surface border border-edge rounded-2xl max-w-xl w-full p-6 shadow-xl space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 text-[11px] font-bold mb-1">
                    <span className="px-2 py-0.5 rounded bg-brand-50 text-brand-700 border border-brand-200">
                      {(selected.brand || 'justmemedia') === 'lexsort' ? 'LexSort' : 'JustMeMedia'}
                    </span>
                    <span className="text-sub">{selected.platform}</span>
                    <span className={`px-2 py-0.5 rounded border ${statusPillClasses(selected.status)}`}>{selected.status}</span>
                  </div>
                  <h3 className="text-lg font-bold text-ink">{selected.title}</h3>
                </div>
                <button onClick={() => setSelected(null)} className="p-1.5 rounded-lg hover:bg-edge text-sub">
                  <X size={16} />
                </button>
              </div>

              {selected.publish_error && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[12px] text-red-700 flex items-start gap-2">
                  <AlertCircle size={14} className="mt-0.5 shrink-0" />
                  <span>{selected.publish_error}</span>
                </div>
              )}

              <div className="max-h-48 overflow-y-auto rounded-lg border border-edge bg-canvas p-3 text-[12px] text-sub whitespace-pre-wrap">
                {selected.body}
              </div>

              <div className="space-y-2">
                <label className="block text-[11px] font-bold uppercase tracking-wider text-faint">
                  Scheduled Slot (local time)
                </label>
                <div className="flex gap-2">
                  <input
                    type="datetime-local"
                    value={scheduleInput}
                    onChange={(e) => setScheduleInput(e.target.value)}
                    className="flex-1 rounded-lg border border-edge bg-canvas px-3 py-2 text-[12px] text-ink"
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleSaveSchedule}
                    className="rounded-lg bg-brand-500 text-white px-4 py-2 text-[12px] font-semibold hover:bg-brand-600 disabled:opacity-50"
                  >
                    Save Slot
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-edge">
                <button
                  type="button"
                  onClick={() => navigate(`/studio?draft=${selected.id}`)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-edge px-3 py-2 text-[12px] font-semibold text-ink hover:bg-edge"
                >
                  <Wand2 size={13} /> Open in Studio
                </button>

                <div className="flex items-center gap-2">
                  {selected.status !== 'Published' && selected.status !== 'Approved' && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleApprove}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 text-white px-3.5 py-2 text-[12px] font-semibold hover:bg-emerald-700 disabled:opacity-50"
                    >
                      <CheckCircle2 size={13} /> Approve
                    </button>
                  )}
                  {selected.status === 'Approved' && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handlePublishNow}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 text-white px-3.5 py-2 text-[12px] font-semibold hover:bg-brand-700 disabled:opacity-50"
                    >
                      <Send size={13} /> Publish Now
                    </button>
                  )}
                  {selected.live_url && (
                    <a
                      href={selected.live_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-[12px] font-semibold text-emerald-700"
                    >
                      Live <ExternalLink size={12} />
                    </a>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
