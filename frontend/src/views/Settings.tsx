import { useEffect, useState } from 'react';
import {
  Settings as SettingsIcon, Shield, Database, Moon, Shuffle,
  RefreshCw, Loader2, CheckCircle, AlertCircle, Key, UserCheck, Save,
  ExternalLink, Copy, CalendarClock, Play
} from 'lucide-react';
import { api } from '../lib/api';
import type { ScheduleConfig } from '../lib/types';
import { useToast } from '../components/Toast';

interface CredentialField {
  key: string;
  label: string;
  placeholder: string;
  help?: string;
}

type BrandId = 'justmemedia' | 'lexsort';
type SocialPlatform = 'x' | 'linkedin' | 'facebook' | 'instagram' | 'youtube' | 'github' | 'website';

const SOCIAL_PLATFORMS: Array<{ id: SocialPlatform; label: string; help: string; note: string; oauthProvider?: 'x' | 'linkedin'; suffixes: Array<{ suffix: string; label: string; placeholder: string }> }> = [
  {
    id: 'website',
    label: 'Website / Blog Webhook',
    help: 'https://justmemedia.ca',
    note: 'Publishes approved brand posts as HMAC-SHA256 signed JSON directly to your own site/CMS endpoint.',
    suffixes: [
      { suffix: 'WEBSITE_WEBHOOK_URL', label: 'Webhook / CMS Endpoint URL', placeholder: 'https://justmemedia.ca/api/contentos' },
      { suffix: 'WEBSITE_SECRET', label: 'Signing Secret (optional)', placeholder: 'Shared HMAC secret' },
      { suffix: 'WEBSITE_SITE_URL', label: 'Public Site Base URL (optional)', placeholder: 'https://justmemedia.ca' },
    ],
  },
  {
    id: 'x',
    label: 'X / Twitter',
    help: 'https://developer.twitter.com/en/portal/dashboard',
    note: 'OAuth 1.0a keys enable tweets + media uploads; or save Client ID/Secret and click Connect via OAuth.',
    oauthProvider: 'x',
    suffixes: [
      { suffix: 'X_CLIENT_ID', label: 'OAuth 2.0 Client ID', placeholder: 'Client ID' },
      { suffix: 'X_CLIENT_SECRET', label: 'OAuth 2.0 Client Secret', placeholder: 'Client secret' },
      { suffix: 'X_ACCESS_TOKEN', label: 'Bearer / OAuth2 Token', placeholder: 'AAAA...' },
      { suffix: 'X_OAUTH_ACCESS_TOKEN', label: 'OAuth 1.0a Access Token', placeholder: '12345-...' },
      { suffix: 'X_CONSUMER_KEY', label: 'Consumer Key (API Key)', placeholder: 'API key' },
      { suffix: 'X_CONSUMER_SECRET', label: 'Consumer Secret', placeholder: 'API secret' },
      { suffix: 'X_ACCESS_TOKEN_SECRET', label: 'Access Token Secret', placeholder: 'Token secret' },
    ],
  },
  {
    id: 'linkedin',
    label: 'LinkedIn',
    help: 'https://www.linkedin.com/developers/',
    note: 'Save Client ID + Secret and click Connect via OAuth, or paste an OAuth Access Token directly.',
    oauthProvider: 'linkedin',
    suffixes: [
      { suffix: 'LINKEDIN_CLIENT_ID', label: 'App Client ID', placeholder: 'Client ID' },
      { suffix: 'LINKEDIN_CLIENT_SECRET', label: 'App Client Secret', placeholder: 'Client secret' },
      { suffix: 'LINKEDIN_ACCESS_TOKEN', label: 'OAuth Access Token', placeholder: 'AQV...' },
      { suffix: 'LINKEDIN_ORGANIZATION_URN', label: 'Organization URN (optional)', placeholder: 'urn:li:organization:...' },
    ],
  },
  {
    id: 'facebook',
    label: 'Facebook Page',
    help: 'https://developers.facebook.com/',
    note: 'Uses a Facebook Page Access Token and numeric Page ID.',
    suffixes: [
      { suffix: 'FACEBOOK_PAGE_ACCESS_TOKEN', label: 'Page Access Token', placeholder: 'EAAG...' },
      { suffix: 'FACEBOOK_PAGE_ID', label: 'Facebook Page ID', placeholder: '1234567890' },
    ],
  },
  {
    id: 'instagram',
    label: 'Instagram Business',
    help: 'https://developers.facebook.com/docs/instagram-api',
    note: 'Shares the linked Facebook Page token + Page ID (or set an Instagram token).',
    suffixes: [
      { suffix: 'INSTAGRAM_ACCESS_TOKEN', label: 'Instagram / Page Access Token', placeholder: 'EAAG...' },
      { suffix: 'FACEBOOK_PAGE_ID', label: 'Linked Facebook Page ID', placeholder: '1234567890' },
    ],
  },
  {
    id: 'youtube',
    label: 'YouTube',
    help: 'https://console.cloud.google.com/apis/credentials',
    note: 'Requires YouTube Data API v3 credentials.',
    suffixes: [
      { suffix: 'YOUTUBE_API_KEY', label: 'YouTube API Key / OAuth Token', placeholder: 'AIza...' },
      { suffix: 'YOUTUBE_CHANNEL_ID', label: 'Channel ID (optional)', placeholder: 'UC...' },
    ],
  },
  {
    id: 'github',
    label: 'GitHub',
    help: 'https://github.com/settings/tokens',
    note: 'Publishes gists/summaries and raises GitHub API rate limits.',
    suffixes: [
      { suffix: 'GITHUB_TOKEN', label: 'Personal Access Token', placeholder: 'ghp_...' },
      { suffix: 'GITHUB_USERNAME', label: 'GitHub Username (optional)', placeholder: 'Just-Me-Media' },
    ],
  },
];

const AI_CREDENTIAL_FIELDS: Record<string, CredentialField[]> = {
  groq: [{ key: 'GROQ_API_KEY', label: 'Groq API Key (Fast Text)', placeholder: 'gsk_...', help: 'https://console.groq.com/keys' }],
  gemini: [{ key: 'GEMINI_API_KEY', label: 'Gemini API Key', placeholder: 'AIza...', help: 'https://aistudio.google.com/app/apikey' }],
  openai: [{ key: 'OPENAI_API_KEY', label: 'OpenAI API Key', placeholder: 'sk-...', help: 'https://platform.openai.com/api-keys' }],
  stability: [{ key: 'STABILITY_API_KEY', label: 'Stability AI API Key', placeholder: 'sk-...', help: 'https://platform.stability.ai' }],
  replicate: [{ key: 'REPLICATE_API_TOKEN', label: 'Replicate API Token', placeholder: 'r8_...', help: 'https://replicate.com' }],
};

const R2_FIELDS: CredentialField[] = [
  { key: 'R2_ACCOUNT_ID', label: 'Cloudflare Account ID', placeholder: '32-char hex account ID', help: 'https://dash.cloudflare.com/' },
  { key: 'R2_BUCKET', label: 'R2 Bucket Name', placeholder: 'contentos-media' },
  { key: 'R2_PUBLIC_BASE_URL', label: 'Public Base URL (r2.dev or custom domain)', placeholder: 'https://media.justmemedia.ca' },
  { key: 'R2_ACCESS_KEY_ID', label: 'R2 Access Key ID', placeholder: 'Access key ID' },
  { key: 'R2_SECRET_ACCESS_KEY', label: 'R2 Secret Access Key', placeholder: 'Secret access key' },
];

function envKeyFor(brand: BrandId, suffix: string): string {
  return `CONTENTOS_${brand.toUpperCase()}_${suffix}`;
}

export default function Settings() {
  const [updateInfo, setUpdateInfo] = useState<{
    ok: boolean;
    current_version: string;
    latest_version: string;
    up_to_date: boolean;
    note?: string;
  }>({ ok: true, current_version: '1.0.3', latest_version: '1.0.3', up_to_date: true });
  const [checking, setChecking] = useState(false);
  const [credentialStatus, setCredentialStatus] = useState<Record<string, boolean>>({});
  const [brandStatus, setBrandStatus] = useState<Record<string, Record<string, boolean>>>({});
  const [r2Ready, setR2Ready] = useState(false);
  const [credentialValues, setCredentialValues] = useState<Record<string, string>>({});
  const [selectedBrand, setSelectedBrand] = useState<BrandId>('justmemedia');
  const [scheduleCfg, setScheduleCfg] = useState<ScheduleConfig>({
    daily_scan_enabled: true,
    daily_scan_time: '06:30',
    brands: ['justmemedia', 'lexsort'],
    platforms: ['LinkedIn', 'X'],
    limit_per_feed: 1,
    last_auto_scan_date: '',
    updated_at: '',
  });
  const [savingSchedule, setSavingSchedule] = useState(false);
  const [runningNow, setRunningNow] = useState(false);
  const [activeTab, setActiveTab] = useState<'accounts' | 'schedule' | 'security' | 'storage' | 'appearance' | 'update'>('accounts');
  const { toast } = useToast();

  const checkForUpdate = async () => {
    setChecking(true);
    try {
      const data = await api.checkUpdate();
      setUpdateInfo(data);
      toast(data.up_to_date ? 'You are up to date' : `New version ${data.latest_version} available`, 'success');
    } catch {
      toast('Failed to check for updates', 'error');
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    checkForUpdate();
    api.getCredentialStatus().then((data) => {
      setCredentialStatus(data.configured || {});
      setBrandStatus(data.brands || {});
      setR2Ready(Boolean(data.r2_configured));
    }).catch(() => {});
    api.getScheduleConfig().then((res) => {
      if (res.config) setScheduleCfg(res.config);
    }).catch(() => {});
  }, []);

  const saveCredential = async (key: string) => {
    const value = (credentialValues[key] || '').trim();
    if (!value) {
      toast('Enter a value before saving', 'error');
      return;
    }
    try {
      const data = await api.saveCredential(key, value);
      setCredentialStatus(data.configured || {});
      setBrandStatus(data.brands || {});
      setR2Ready(Boolean(data.r2_configured));
      setCredentialValues((prev) => ({ ...prev, [key]: '' }));
      toast(`Saved ${key} securely`, 'success');
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Could not save credential', 'error');
    }
  };

  const handleSaveSchedule = async () => {
    setSavingSchedule(true);
    try {
      const res = await api.saveScheduleConfig(scheduleCfg);
      setScheduleCfg(res.config);
      toast('Daily schedule saved', 'success');
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Could not save schedule', 'error');
    } finally {
      setSavingSchedule(false);
    }
  };

  const handleRunNow = async () => {
    setRunningNow(true);
    try {
      const res = await api.runScheduleNow();
      toast(`Queued ${res.job_ids.length} scan job(s) for ${res.brands.join(', ')}`, 'success');
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Could not queue scan', 'error');
    } finally {
      setRunningNow(false);
    }
  };

  const toggleScheduleBrand = (brand: string) => {
    setScheduleCfg((prev) => {
      const exists = prev.brands.includes(brand);
      const next = exists ? prev.brands.filter((b) => b !== brand) : [...prev.brands, brand];
      return { ...prev, brands: next.length ? next : ['justmemedia'] };
    });
  };

  const toggleSchedulePlatform = (platform: string) => {
    setScheduleCfg((prev) => {
      const exists = prev.platforms.includes(platform);
      const next = exists ? prev.platforms.filter((p) => p !== platform) : [...prev.platforms, platform];
      return { ...prev, platforms: next.length ? next : ['LinkedIn'] };
    });
  };

  const handleOAuthConnect = async (provider: 'linkedin' | 'x') => {
    try {
      const res = await api.startOAuth(provider, selectedBrand);
      window.open(res.auth_url, '_blank', 'noopener,noreferrer');
      toast(`Opened ${provider.toUpperCase()} authorization in your browser`, 'success');
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Could not start OAuth', 'error');
    }
  };

  const copyTemplate = (keys: string[]) => {
    const lines = keys.map((k) => `${k}=<your_value>`).join('\n');
    navigator.clipboard.writeText(lines).then(() => toast('Copied env template', 'success'));
  };

  const tabs = [
    { id: 'accounts', label: 'Accounts & Keys', icon: UserCheck },
    { id: 'schedule', label: 'Daily Schedule', icon: CalendarClock },
    { id: 'security', label: 'Security', icon: Shield },
    { id: 'storage', label: 'Storage', icon: Database },
    { id: 'appearance', label: 'Appearance', icon: Moon },
    { id: 'update', label: 'Updates', icon: Shuffle },
  ] as const;

  return (
    <div className="h-full overflow-y-auto p-8 bg-canvas animate-fade-up">
      <div className="max-w-4xl mx-auto">
        <div className="flex items-center gap-3 mb-8">
          <div className="w-11 h-11 rounded-xl bg-brand-50 border border-brand-200 flex items-center justify-center">
            <SettingsIcon size={20} className="text-brand-600" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-ink">Settings</h1>
            <p className="text-[13px] text-sub">Configure brand social accounts, AI providers, and daily automation.</p>
          </div>
        </div>

        <div className="card p-2 mb-6">
          <div className="flex flex-wrap gap-1">
            {tabs.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`flex items-center gap-2 rounded-lg px-4 py-2 text-[13px] font-medium transition-all ${
                    isActive ? 'bg-brand-500 text-white' : 'text-sub hover:bg-edge hover:text-ink'
                  }`}
                >
                  <Icon size={14} />
                  {tab.label}
                </button>
              );
            })}
          </div>
        </div>

        {activeTab === 'accounts' && (
          <div className="space-y-5">
            {/* Brand Accounts Section */}
            <section className="card p-5">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                <div>
                  <h2 className="text-[13px] font-bold text-ink">Social Brand Accounts</h2>
                  <p className="text-[12px] text-sub">
                    Save separate API credentials for <strong>JustMeMedia</strong> and <strong>LexSort</strong>. Base keys act as fallback when brand keys are unset.
                  </p>
                </div>
                <div className="inline-flex rounded-lg border border-edge bg-surface p-0.5">
                  {(['justmemedia', 'lexsort'] as const).map((b) => (
                    <button
                      key={b}
                      type="button"
                      onClick={() => setSelectedBrand(b)}
                      className={`px-3.5 py-1.5 rounded-md text-[12px] font-semibold ${
                        selectedBrand === b ? 'bg-brand-500 text-white' : 'text-sub hover:text-ink'
                      }`}
                    >
                      {b === 'lexsort' ? 'LexSort' : 'JustMeMedia'}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-4">
                {SOCIAL_PLATFORMS.map((plat) => {
                  const isConnected = Boolean(brandStatus[selectedBrand]?.[plat.id]);
                  const keysForCopy = plat.suffixes.map((s) => envKeyFor(selectedBrand, s.suffix));
                  return (
                    <div key={plat.id} className="border border-edge rounded-xl p-4 bg-surface">
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                        <div className="flex items-center gap-2">
                          <h3 className="text-[14px] font-semibold text-ink">
                            {plat.label} ({selectedBrand === 'lexsort' ? 'LexSort' : 'JustMeMedia'})
                          </h3>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                              isConnected
                                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                                : 'bg-edge/40 text-faint border-edge'
                            }`}
                          >
                            {isConnected ? 'Configured' : 'Not configured'}
                          </span>
                        </div>
                        <div className="flex items-center gap-3 text-[11px]">
                          {plat.oauthProvider && (
                            <button
                              type="button"
                              onClick={() => handleOAuthConnect(plat.oauthProvider!)}
                              className="inline-flex items-center gap-1 rounded-md bg-brand-50 border border-brand-200 px-2 py-1 text-brand-700 font-semibold hover:bg-brand-100"
                            >
                              Connect via OAuth <ExternalLink size={10} />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => copyTemplate(keysForCopy)}
                            className="inline-flex items-center gap-1 text-sub hover:text-ink"
                          >
                            <Copy size={11} /> Copy env names
                          </button>
                          <a
                            href={plat.help}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-brand-600 hover:underline inline-flex items-center gap-1"
                          >
                            Developer Portal <ExternalLink size={11} />
                          </a>
                        </div>
                      </div>
                      <p className="text-[11px] text-sub mb-3">{plat.note}</p>
                      <div className="space-y-2">
                        {plat.suffixes.map((item) => {
                          const envKey = envKeyFor(selectedBrand, item.suffix);
                          const baseKey = `CONTENTOS_${item.suffix}`;
                          const hasExact = Boolean(credentialStatus[envKey]);
                          const hasFallback = Boolean(credentialStatus[baseKey]);
                          return (
                            <div key={envKey} className="flex flex-col sm:flex-row sm:items-center gap-2">
                              <div className="sm:w-56 text-[11px]">
                                <div className="font-medium text-ink">{item.label}</div>
                                <div className="text-[10px] font-mono text-faint truncate">
                                  {envKey} {hasExact ? '✓' : hasFallback ? '(uses base key)' : ''}
                                </div>
                              </div>
                              <div className="flex-1 flex gap-2">
                                <input
                                  type="password"
                                  value={credentialValues[envKey] || ''}
                                  onChange={(e) => setCredentialValues((prev) => ({ ...prev, [envKey]: e.target.value }))}
                                  placeholder={hasExact ? 'Saved — enter to replace' : item.placeholder}
                                  className="flex-1 rounded-lg border border-edge bg-canvas px-3 py-1.5 text-[12px] text-ink placeholder-faint focus:border-brand-500 focus:outline-none"
                                  autoComplete="off"
                                />
                                <button
                                  type="button"
                                  onClick={() => saveCredential(envKey)}
                                  className="inline-flex items-center gap-1 rounded-lg bg-brand-500 text-white px-3 py-1.5 text-[12px] font-semibold hover:bg-brand-600"
                                >
                                  <Save size={12} /> Save
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            {/* Public Media Hosting (Cloudflare R2 for Instagram & Website) */}
            <section className="card p-5">
              <div className="flex items-center justify-between gap-2 mb-2">
                <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint">
                  Public Media Hosting (Cloudflare R2)
                </h2>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                    r2Ready ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-edge/40 text-faint border-edge'
                  }`}
                >
                  {r2Ready ? 'Configured' : 'Not configured'}
                </span>
              </div>
              <p className="text-[12px] text-sub mb-4">
                Automatically uploads local <code className="bg-edge px-1 rounded font-mono">/api/media/</code> images to public HTTPS URLs so <strong>Instagram</strong> and <strong>Website</strong> posts include images.
              </p>
              <div className="space-y-2.5">
                {R2_FIELDS.map((f) => (
                  <div key={f.key} className="flex flex-col sm:flex-row sm:items-center gap-2">
                    <div className="sm:w-64 text-[11px]">
                      <div className="font-medium text-ink">{f.label}</div>
                      <div className="text-[10px] font-mono text-faint">
                        {f.key} {credentialStatus[f.key] ? '✓' : ''}
                      </div>
                    </div>
                    <div className="flex-1 flex gap-2">
                      <input
                        type={f.key.includes('SECRET') || f.key.includes('KEY') ? 'password' : 'text'}
                        value={credentialValues[f.key] || ''}
                        onChange={(e) => setCredentialValues((prev) => ({ ...prev, [f.key]: e.target.value }))}
                        placeholder={credentialStatus[f.key] ? 'Saved — enter to replace' : f.placeholder}
                        className="flex-1 rounded-lg border border-edge bg-canvas px-3 py-1.5 text-[12px] text-ink placeholder-faint focus:border-brand-500 focus:outline-none"
                        autoComplete="off"
                      />
                      <button
                        type="button"
                        onClick={() => saveCredential(f.key)}
                        className="inline-flex items-center gap-1 rounded-lg bg-brand-500 text-white px-3 py-1.5 text-[12px] font-semibold hover:bg-brand-600"
                      >
                        <Save size={12} /> Save
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {/* AI & Image Providers */}
            <section className="card p-5 border-brand-200 bg-brand-50/30">
              <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint mb-3 flex items-center gap-2">
                <Key size={14} /> AI Text &amp; Image Generation Keys
              </h2>
              <p className="text-[12px] text-sub mb-4">
                Local <strong>Ollama</strong> and <strong>Draw Things</strong> run free without keys. When cloud quotas hit 429/503, ContentOS automatically falls back to local Ollama.
              </p>
              <div className="space-y-3">
                {Object.entries(AI_CREDENTIAL_FIELDS).map(([provider, fields]) => {
                  const f = fields[0];
                  return (
                    <div key={provider} className="border border-edge rounded-lg p-3 bg-surface">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[13px] font-medium text-ink">{f.label}</span>
                        <div className="flex items-center gap-3 text-[11px]">
                          <span className={credentialStatus[f.key] ? 'text-emerald-600 font-semibold' : 'text-faint'}>
                            {credentialStatus[f.key] ? 'Configured' : 'Not configured'}
                          </span>
                          {f.help && (
                            <a href={f.help} target="_blank" rel="noopener noreferrer" className="text-brand-600 hover:underline inline-flex items-center gap-1">
                              Get key <ExternalLink size={11} />
                            </a>
                          )}
                        </div>
                      </div>
                      <div className="flex gap-2">
                        <input
                          type="password"
                          value={credentialValues[f.key] || ''}
                          onChange={(e) => setCredentialValues((prev) => ({ ...prev, [f.key]: e.target.value }))}
                          placeholder={credentialStatus[f.key] ? 'Saved — enter to replace' : f.placeholder}
                          className="flex-1 rounded-lg border border-edge bg-canvas px-3 py-1.5 text-[12px] text-ink placeholder-faint focus:border-brand-500 focus:outline-none"
                          autoComplete="off"
                        />
                        <button
                          type="button"
                          onClick={() => saveCredential(f.key)}
                          className="inline-flex items-center gap-1 rounded-lg bg-brand-500 text-white px-3 py-1.5 text-[12px] font-semibold hover:bg-brand-600"
                        >
                          <Save size={12} /> Save
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          </div>
        )}

        {activeTab === 'schedule' && (
          <section className="card p-5 space-y-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-[14px] font-bold text-ink flex items-center gap-2">
                  <CalendarClock size={16} className="text-brand-600" /> Daily Automation Schedule
                </h2>
                <p className="text-[12px] text-sub mt-0.5">
                  Automatically scans Watchlist feeds, verifies facts, drafts posts, and generates images. Drafts still wait for your <strong>Approve &amp; Schedule</strong> gate before publishing.
                </p>
              </div>
              <button
                type="button"
                disabled={runningNow}
                onClick={handleRunNow}
                className="inline-flex items-center gap-1.5 rounded-lg border border-brand-300 bg-brand-50 text-brand-700 px-3.5 py-2 text-[12px] font-semibold hover:bg-brand-100 disabled:opacity-50"
              >
                {runningNow ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />}
                Run Scan Now
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <label className="flex items-center justify-between rounded-xl border border-edge bg-surface p-3.5 cursor-pointer">
                <div>
                  <div className="text-[13px] font-semibold text-ink">Enable Daily Auto-Scan</div>
                  <div className="text-[11px] text-sub">Queues feed scans at your chosen local time</div>
                </div>
                <input
                  type="checkbox"
                  checked={scheduleCfg.daily_scan_enabled}
                  onChange={(e) => setScheduleCfg((prev) => ({ ...prev, daily_scan_enabled: e.target.checked }))}
                  className="h-4 w-4 accent-brand-600"
                />
              </label>

              <div className="rounded-xl border border-edge bg-surface p-3.5">
                <label className="block text-[12px] font-semibold text-ink mb-1">Daily Run Time (Local)</label>
                <input
                  type="time"
                  value={scheduleCfg.daily_scan_time}
                  onChange={(e) => setScheduleCfg((prev) => ({ ...prev, daily_scan_time: e.target.value }))}
                  className="rounded-lg border border-edge bg-canvas px-3 py-1.5 text-[13px] text-ink"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="rounded-xl border border-edge bg-surface p-3.5">
                <div className="text-[12px] font-semibold text-ink mb-2">Brands to Draft For</div>
                <div className="flex gap-2">
                  {(['justmemedia', 'lexsort'] as const).map((b) => {
                    const active = scheduleCfg.brands.includes(b);
                    return (
                      <button
                        key={b}
                        type="button"
                        onClick={() => toggleScheduleBrand(b)}
                        className={`px-3 py-1.5 rounded-lg text-[12px] font-semibold border ${
                          active ? 'bg-brand-500 text-white border-brand-500' : 'bg-canvas text-sub border-edge'
                        }`}
                      >
                        {b === 'lexsort' ? 'LexSort' : 'JustMeMedia'}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-xl border border-edge bg-surface p-3.5">
                <div className="text-[12px] font-semibold text-ink mb-2">Target Platforms</div>
                <div className="flex flex-wrap gap-1.5">
                  {['LinkedIn', 'X', 'Website', 'Facebook', 'Instagram', 'YouTube', 'GitHub'].map((plat) => {
                    const active = scheduleCfg.platforms.includes(plat);
                    return (
                      <button
                        key={plat}
                        type="button"
                        onClick={() => toggleSchedulePlatform(plat)}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border ${
                          active ? 'bg-brand-500 text-white border-brand-500' : 'bg-canvas text-sub border-edge'
                        }`}
                      >
                        {plat}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between pt-2 border-t border-edge">
              <span className="text-[11px] text-sub">
                Last auto-scan date: <strong>{scheduleCfg.last_auto_scan_date || 'Never'}</strong>
              </span>
              <button
                type="button"
                disabled={savingSchedule}
                onClick={handleSaveSchedule}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 text-white px-4 py-2 text-[12px] font-semibold hover:bg-brand-600 disabled:opacity-50"
              >
                <Save size={13} /> Save Schedule
              </button>
            </div>
          </section>
        )}

        {activeTab === 'security' && (
          <section className="card p-5">
            <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint mb-4 flex items-center gap-2">
              <Shield size={14} /> Security
            </h2>
            <p className="text-[12px] text-faint mb-4">
              These protections are enforced by the local server and cannot be turned off here.
            </p>
            <div className="space-y-3">
              <div className="flex items-center justify-between text-[13px] text-sub">
                <span>Require human approval before any post publishes</span>
                <span className="flex items-center gap-1 text-emerald-600 text-[11px] font-semibold"><CheckCircle size={14} /> Enforced</span>
              </div>
              <div className="flex items-center justify-between text-[13px] text-sub">
                <span>Localhost-only host guard (127.0.0.1)</span>
                <span className="flex items-center gap-1 text-emerald-600 text-[11px] font-semibold"><CheckCircle size={14} /> Enforced</span>
              </div>
              <div className="border-t border-edge pt-4 mt-4">
                <h3 className="text-[12px] font-bold uppercase tracking-widest text-faint mb-2">Credential Storage</h3>
                <p className="text-[13px] text-sub leading-relaxed">
                  All API keys are stored in <code className="bg-edge px-1.5 py-0.5 rounded text-[12px] font-mono">~/.secure_keys/.env</code>{' '}
                  and never committed to version control.
                </p>
              </div>
            </div>
          </section>
        )}

        {activeTab === 'storage' && (
          <section className="card p-5">
            <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint mb-4 flex items-center gap-2">
              <Database size={14} /> Storage
            </h2>
            <p className="text-[13px] text-sub leading-relaxed">
              Database is stored locally in your OS application-data folder. Nothing is uploaded to the cloud by default.
            </p>
          </section>
        )}

        {activeTab === 'update' && (
          <section className="card p-5">
            <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint mb-4 flex items-center gap-2">
              <Shuffle size={14} /> Auto-Update
            </h2>
            <div className="flex items-center justify-between mb-3">
              <div>
                <div className="text-[13px] font-medium text-ink">
                  {updateInfo.up_to_date ? (
                    <><CheckCircle size={16} className="inline text-green-500" /> You are up to date</>
                  ) : (
                    <><AlertCircle size={16} className="inline text-amber-500" /> Update available</>
                  )}
                </div>
                <div className="text-[12px] text-sub">Version {updateInfo.current_version}</div>
              </div>
              <button
                onClick={checkForUpdate}
                disabled={checking}
                className="flex items-center gap-2 rounded-lg border border-edge bg-surface px-3 py-2 text-[13px] font-medium hover:border-edgehover transition-colors"
              >
                {checking ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
                Check
              </button>
            </div>
            {updateInfo.note && <p className="text-[12px] text-faint mt-2">Note: {updateInfo.note}</p>}
          </section>
        )}

        {activeTab === 'appearance' && (
          <section className="card p-5">
            <h2 className="text-[12px] font-bold uppercase tracking-widest text-faint mb-4 flex items-center gap-2">
              <Moon size={14} /> Appearance
            </h2>
            <div className="flex items-center gap-3">
              <span className="text-[13px] text-sub">Theme</span>
              <div className="flex items-center gap-2">
                <span className="rounded-lg border border-brand-500 bg-brand-50 text-brand-700 px-3 py-1.5 text-[12px] font-semibold">Light</span>
                <span className="rounded-lg border border-edge bg-surface text-sub px-3 py-1.5 text-[12px] font-medium">Dark</span>
              </div>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
