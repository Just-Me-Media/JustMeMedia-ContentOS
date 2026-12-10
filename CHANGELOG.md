# Changelog

All notable changes to JustMeMedia ContentOS will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0] - 2026-12-09

### Added
- **Website / CMS Auto-Publisher (`app/platforms/website.py`):** Publishes approved brand drafts as HMAC-SHA256 signed JSON payloads to `JustMeMedia` and `LexSort` site endpoints with SSRF URL validation.
- **Competitor Feed Monitor (`/competitors`):** Tracks AI lab and industry feeds, calculates topic overlap and gap scores against existing drafts/sources, and lets you draft uncovered gaps in 1 click.
- **Cloudflare R2 Public Media Bridge (`app/media_host.py`):** Standard-library AWS SigV4 upload so local `/api/media/` images automatically resolve to public HTTPS URLs for Instagram and Website publishing.
- **In-App OAuth Connect Flows (`Settings → Accounts & Keys`):** Built-in LinkedIn OAuth 2.0 and X OAuth 2.0 PKCE start/callback routes (`/api/oauth/*/start`, `/oauth/*/callback`) storing brand-scoped tokens in `~/.secure_keys/.env`.

## [1.1.0] - 2026-12-09

### Added
- **Multi-brand operations (`JustMeMedia` & `LexSort`):** `drafts` and `jobs` track `brand`, `run_roundtable()` adapts voice/focus per brand, and social adapters (`x`, `linkedin`, `facebook`, `instagram`, `youtube`, `github`) support brand-scoped credentials (`CONTENTOS_<BRAND>_*`) with base-key fallback and Settings UI management.
- **Durable automation & daily schedule:** SQLite-backed job pipeline (`app/job_runner.py`, `/jobs`), configurable daily scan schedule (`schedule_config`, `/api/schedule-config`, `/api/schedule-run-now`), and `KeepAlive` macOS LaunchAgent.
- **Resilient AI text fallback:** `call_ai()` automatically falls back to local Ollama or OpenAI when Gemini hits `429`/`503` quota or availability errors.
- **Visual Calendar & Analytics Dashboard:** Month/Week Calendar grid with brand/status filters, unscheduled queue sidebar, and inspector modal; new `/analytics` dashboard (`/api/analytics`) tracking funnel throughput, brand/platform split, 14-day trend, source quality, and job reliability.
- **Brand logo asset management & OCR guard:** Curated SVG logo registry (`brand/logos/`), trust-safe branded image composition (`compose_branded_image()` with SVG fallback), and macOS OCR text-artifact filtering (`scripts/ocr_image.swift`).

### Fixed
- `auto_publish_scheduled_drafts()` now starts unconditionally in `main()` (notifications remain gated by `NOTIFICATIONS_ENABLED`), normalizes ISO `T` `scheduled_for` timestamps, and loads all allowlisted keys from `~/.secure_keys/.env` on startup.
- Updated LinkedIn publishing adapter to target `/rest/posts` with `LinkedIn-Version` header and added local `/api/media/` byte loading for X and Facebook uploads.

## [1.0.3] - 2026-11-17

### Added
- **Deep fact verification:** source articles are no longer trusted blindly. When drafting from a URL, checkable claims are extracted, searched against independent web sources, and adjudicated. Confirmed / corrected / unverifiable verdicts are fed to the drafter and fact-checker as authoritative, so mistakes in the source are overridden rather than repeated.
- A visible "Deep Fact Verification" panel in Content Studio shows every claim, its verdict, the corrected version, and the evidence URL. Includes a "Verify Facts" button for on-demand checks and a `/api/verify` endpoint.
- Verification reports are stored with each draft (migrated `verification_report` column) and surfaced as a warning toast when corrections are found.

### Fixed
- Discover now navigates to Content Studio (was going to the Dashboard, dropping the draft state).

## [1.0.2] - 2026-11-17

### Fixed
- **X formatting unified:** a single weighted-length counter (URLs = 23 chars, emoji = 2) now drives `format_for_x`, `format_as_thread` and the X publish adapter. No more naive `[:277]` truncation that could cut a URL or hashtag mid-token.
- **Dead schema removed:** `content_items` / `content_versions` / `claims` tables and their unused API endpoints were removed (nothing wrote to them; `drafts` + `draft_versions` + `sources` are the real model), along with the unreferenced legacy `server.windows.py` / `server.head.py` snapshots that duplicated them.
- **Carousel CTA configurable:** `format_as_carousel()` accepts a `handle` (env `CONTENTOS_BRAND_HANDLE`), replacing the hardcoded `@JustMeMedia`.

## [1.0.1] - 2026-11-17

### Fixed
- GitHub Weekly: offline sample data is now visibly labeled in the UI and cannot generate a post until live data is fetched; the `sample` flag persists through storage and the generated bundle.
- Auto-update: 404 ("no releases published") is no longer reported as a failed check.
- Timezone: GitHub snapshots and weekly lookups share one local-date clock.
- Frontend: restored Studio / Calendar / GitHub Weekly / Sources routes; cache headers prevent stale UI after updates.

## [1.0.0] - 2026-11-13

### Added

#### Source Watchlist (User-Friendly Content Discovery)
- New `/watchlist` page for managing RSS feed sources
- Add/remove feeds via URL or curated presets (TechCrunch, Wired, Hacker News, OpenAI, etc.)
- Auto-queue new stories from watchlist feeds at daily 6:30 AM scan
- Toggle feeds on/off without deleting
- Edit feed metadata (label, category)
- Search and filter watchlist items
- Backend: `source_watchlist` table with CRUD operations
- API endpoints: `/api/watchlist`, `/api/watchlist/add`, `/api/watchlist/update`, `/api/watchlist/remove`, `/api/watchlist/check`, `/api/watchlist/scan`
- Worker now uses watchlist feeds as primary source

#### Unified Image Generation
- Local Draw Things integration (macOS, Apple Silicon)
- OpenAI DALL-E 3 support (`OPENAI_API_KEY`)
- Stability AI (SDXL) support (`STABILITY_API_KEY`)
- Replicate FLUX support (`REPLICATE_API_TOKEN`)
- Provider selection via `IMAGE_PROVIDER` env var: auto, drawthings, openai, stability, replicate
- Auto-image generation on post creation (`/api/generate` with `auto_image: true`)
- Cloud fallbacks when Draw Things unavailable

#### Auto-Update System
- `check_for_update()` function using GitHub Releases API
- `/api/update` endpoint for frontend polling
- Settings page now shows update status with changelog
- Silent background update checks at startup

#### Secure Credential Management
- Added X/Twitter OAuth 1.0a credentials support
- `CONTENTOS_X_OAUTH_ACCESS_TOKEN` environment variable
- Updated `_oauth1()` to return 4-tuple: (consumer_key, consumer_secret, access_token, access_token_secret)
- Updated `_oauth1_header()` to use OAuth 1.0a when full credentials available
- Added X credentials to `_ENV_KEY_FALLBACK` for secure loading

#### Frontend Improvements
- New `Watchlist` view (`/src/views/Watchlist.tsx`)
- Updated `Settings` view with update checking
- API client: `getWatchlist`, `addWatchlistItem`, `updateWatchlistItem`, `removeWatchlistItem`, `checkWatchlist`, `scanWatchlist`, `checkUpdate`
- Types: Added `WatchlistItem` interface

#### Distribution & Packaging
- `scripts/dist.sh` - macOS/Windows distribution builder
- `scripts/dist-windows.ps1` - Windows PowerShell distribution script
- `SIGN.md` - Code signing documentation for enterprise distribution
- Frontend builds to `static/` directory

#### Backend Infrastructure
- `CONTENTOS_VERSION` constant for version tracking
- `GITHUB_REPO` constant for update checks
- Image provider status: `/api/image-providers` endpoint
- Watchlist table with migration support

### Security
- X/Twitter credentials no longer exposed in chat
- All credentials loaded from secure keys file or environment variables
- DNS-rebinding protection maintained (127.0.0.1, localhost only)
- CSRF protection on all POST requests
- 2MB request size limit enforced

### Fixed
- Rich text editor formatting now applies to highlighted text
- Version snapshots include `body_html` for proper revert
- Publish flow shows spinner and success/error toasts
- Mark as published button works without API credentials

## [0.9.0] - Previous Release

See commit history for previous changes.