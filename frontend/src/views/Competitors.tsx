import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Radar, Plus, RefreshCw, Trash2, Wand2, X, ExternalLink, Loader2 } from 'lucide-react';
import { api } from '../lib/api';
import type { CompetitorFeed, CompetitorItem } from '../lib/types';
import { useToast } from '../components/Toast';

const PRESETS = [
  { name: 'OpenAI News', feed_url: 'https://openai.com/news/rss.xml', brand: 'justmemedia', category: 'AI Lab' },
  { name: 'Google DeepMind / AI', feed_url: 'https://blog.google/technology/ai/rss/', brand: 'justmemedia', category: 'AI Lab' },
  { name: 'Anthropic News (RSS bridge)', feed_url: 'https://huggingface.co/blog/feed.xml', brand: 'justmemedia', category: 'AI Lab' },
  { name: 'Clio Legal Tech Blog', feed_url: 'https://www.clio.com/blog/feed/', brand: 'lexsort', category: 'LegalTech' },
  { name: 'Artificial Lawyer', feed_url: 'https://www.artificiallawyer.com/feed/', brand: 'lexsort', category: 'LegalTech' },
];

export default function Competitors() {
  const [feeds, setFeeds] = useState<CompetitorFeed[]>([]);
  const [items, setItems] = useState<CompetitorItem[]>([]);
  const [name, setName] = useState('');
  const [feedUrl, setFeedUrl] = useState('');
  const [brand, setBrand] = useState<'justmemedia' | 'lexsort'>('justmemedia');
  const [category, setCategory] = useState('AI Lab');
  const [scanning, setScanning] = useState(false);
  const [draftingId, setDraftingId] = useState<number | null>(null);
  const navigate = useNavigate();
  const { toast } = useToast();

  const load = () => {
    api.getCompetitors().then((res) => {
      setFeeds(res.feeds || []);
      setItems(res.items || []);
    }).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!feedUrl.trim()) {
      toast('Enter a feed URL', 'error');
      return;
    }
    try {
      await api.addCompetitor({ name: name.trim() || feedUrl.trim(), feed_url: feedUrl.trim(), brand, category });
      setName('');
      setFeedUrl('');
      toast('Competitor feed added', 'success');
      load();
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Could not add competitor feed', 'error');
    }
  };

  const handlePreset = async (preset: typeof PRESETS[number]) => {
    try {
      await api.addCompetitor(preset);
      toast(`Added ${preset.name}`, 'success');
      load();
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Could not add preset', 'error');
    }
  };

  const handleScan = async (id?: number) => {
    setScanning(true);
    try {
      const res = await api.scanCompetitors(id);
      setFeeds(res.feeds || []);
      setItems(res.items || []);
      toast(`Scanned ${res.feeds_checked} feed(s) · ${res.new_items} new topic(s)`, 'success');
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Scan failed', 'error');
    } finally {
      setScanning(false);
    }
  };

  const handleDraftGap = async (item: CompetitorItem) => {
    setDraftingId(item.id);
    try {
      const res = await api.oneClickDraft({
        title: item.title,
        url: item.url,
        snippet: item.summary,
        platform: 'LinkedIn',
        tone: 'thought_leadership',
        provider: 'auto',
        deep_research: true,
        brand: item.brand,
      });
      if (res.ok) {
        toast('Gap drafted! Opening Studio...', 'success');
        navigate('/studio');
      } else {
        toast(res.error || 'Could not draft topic gap', 'error');
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Draft failed', 'error');
    } finally {
      setDraftingId(null);
    }
  };

  return (
    <div className="h-full overflow-y-auto p-8 bg-canvas animate-fade-up">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-brand-50 border border-brand-200 flex items-center justify-center">
              <Radar size={20} className="text-brand-600" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-ink">Competitor Feed Monitor</h1>
              <p className="text-[12px] text-sub">
                Track AI labs &amp; industry competitors, score topic overlap against your drafts, and turn uncovered gaps into posts.
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={scanning || feeds.length === 0}
            onClick={() => handleScan()}
            className="inline-flex items-center gap-2 rounded-lg bg-brand-500 text-white px-4 py-2 text-[12px] font-semibold hover:bg-brand-600 disabled:opacity-50"
          >
            {scanning ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            Scan Competitors
          </button>
        </div>

        {/* Add Feed + Presets */}
        <section className="card p-5 space-y-4">
          <form onSubmit={handleAdd} className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Competitor / Lab Name"
              className="md:col-span-3 rounded-lg border border-edge bg-canvas px-3 py-2 text-[12px] text-ink"
            />
            <input
              value={feedUrl}
              onChange={(e) => setFeedUrl(e.target.value)}
              placeholder="https://example.com/feed.xml"
              className="md:col-span-4 rounded-lg border border-edge bg-canvas px-3 py-2 text-[12px] text-ink"
            />
            <select
              value={brand}
              onChange={(e) => setBrand(e.target.value as 'justmemedia' | 'lexsort')}
              className="md:col-span-2 rounded-lg border border-edge bg-canvas px-3 py-2 text-[12px] font-semibold text-ink"
            >
              <option value="justmemedia">JustMeMedia</option>
              <option value="lexsort">LexSort</option>
            </select>
            <input
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="Category"
              className="md:col-span-2 rounded-lg border border-edge bg-canvas px-3 py-2 text-[12px] text-ink"
            />
            <button
              type="submit"
              className="md:col-span-1 inline-flex items-center justify-center gap-1 rounded-lg bg-brand-500 text-white px-3 py-2 text-[12px] font-semibold hover:bg-brand-600"
            >
              <Plus size={14} /> Add
            </button>
          </form>

          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className="text-faint font-semibold">Quick presets:</span>
            {PRESETS.map((p) => (
              <button
                key={p.feed_url}
                type="button"
                onClick={() => handlePreset(p)}
                className="rounded-full border border-edge bg-surface px-2.5 py-1 text-sub hover:border-brand-400 hover:text-ink transition-colors"
              >
                + {p.name} ({p.brand === 'lexsort' ? 'LexSort' : 'JMM'})
              </button>
            ))}
          </div>
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Monitored Feeds */}
          <section className="card p-4 h-fit space-y-3">
            <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint">
              Tracked Feeds ({feeds.length})
            </h2>
            {feeds.length === 0 ? (
              <p className="text-[12px] text-sub">Add a preset or RSS feed above to begin monitoring.</p>
            ) : (
              <div className="space-y-2">
                {feeds.map((f) => (
                  <div key={f.id} className="rounded-lg border border-edge bg-surface p-3 text-[12px]">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-semibold text-ink truncate">{f.name}</div>
                        <div className="text-[10px] text-sub">
                          {f.brand === 'lexsort' ? 'LexSort' : 'JustMeMedia'} · {f.category}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => api.removeCompetitor(f.id).then(load).catch(() => {})}
                        className="text-faint hover:text-red-600 p-1"
                        title="Remove feed"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                    {f.last_error && <div className="mt-1 text-[10px] text-amber-700 truncate">{f.last_error}</div>}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Ranked Topic Gaps */}
          <section className="card p-5 lg:col-span-2 space-y-3">
            <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint">
              Topic Gaps Ranked by Opportunity ({items.length})
            </h2>
            {items.length === 0 ? (
              <p className="text-[12px] text-sub">
                No competitor stories scanned yet. Click <strong>Scan Competitors</strong> after adding feeds.
              </p>
            ) : (
              <div className="space-y-3">
                {items.map((item) => (
                  <div key={item.id} className="rounded-xl border border-edge bg-surface p-4 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded bg-brand-50 text-brand-700 font-bold border border-brand-200">
                          {item.brand === 'lexsort' ? 'LexSort' : 'JustMeMedia'}
                        </span>
                        <span className="font-semibold text-sub">{item.feed_name}</span>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded-full font-bold border ${
                          item.gap_score >= 80
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : item.gap_score >= 50
                            ? 'bg-amber-50 text-amber-800 border-amber-200'
                            : 'bg-edge/40 text-sub border-edge'
                        }`}
                      >
                        Gap {item.gap_score}% · Overlap {item.topic_overlap}%
                      </span>
                    </div>

                    <div className="text-[14px] font-bold text-ink">{item.title}</div>
                    {item.summary && <p className="text-[12px] text-sub line-clamp-2">{item.summary}</p>}

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <a
                        href={item.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-brand-600 hover:underline"
                      >
                        Source article <ExternalLink size={11} />
                      </a>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => api.dismissCompetitorItem(item.id).then(load).catch(() => {})}
                          className="inline-flex items-center gap-1 rounded-lg border border-edge px-2.5 py-1.5 text-[11px] font-semibold text-sub hover:text-ink"
                        >
                          <X size={12} /> Dismiss
                        </button>
                        <button
                          type="button"
                          disabled={draftingId === item.id}
                          onClick={() => handleDraftGap(item)}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 text-white px-3 py-1.5 text-[11px] font-semibold hover:bg-brand-600 disabled:opacity-50"
                        >
                          {draftingId === item.id ? <Loader2 size={12} className="animate-spin" /> : <Wand2 size={12} />}
                          Draft Gap
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
