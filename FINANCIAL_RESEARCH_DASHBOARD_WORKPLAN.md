# Financial Research Dashboard Workplan

Last updated: 2026-05-04

## 1. Product Goal

Build a local 24/7 financial research dashboard that tracks selected X users, captures every authored post and reply, links market mentions to stocks/crypto/assets, records reference prices when an asset is first mentioned, and maintains a continuously updated thesis summary for each tracked user and asset.

Initial tracked users:

- @jrouldz
- @aleabitoreddit

Target scale:

- MVP: 2 tracked users
- Later: up to 10 tracked users

Primary deployment target:

- Local Mac mini running continuously
- Private GitHub repository for source code
- Local/private database; no X content or API secrets committed to GitHub

## 2. Non-Negotiable Constraints

### X API Access

The user does not currently have X developer access. The first engineering milestone must therefore be an access and feasibility spike, not dashboard UI.

Required first steps:

- Create an X developer account.
- Create a developer project and app.
- Configure OAuth user-context authentication.
- Validate access to the two target users' timelines.
- Validate whether subscriber-only posts are available through official API access when authenticated as the subscribed account.

Important risk:

- X's public docs describe API access to public conversation and timeline endpoints. Subscriber-only content may not be available through official endpoints, even if the authenticated user can see it in the X UI.
- If subscriber-only posts are not available through the official API, do not build the production system around cookie scraping or browser automation. That would be brittle and may create account or policy risk.

### Subscriber-Only Content Policy

If subscriber-only posts are available through official user-authenticated API access:

- Store them only in the local/private database.
- Do not publish them.
- Do not expose them through a public web app.
- Keep the repo private.
- Do not commit downloaded X content to GitHub.

If subscriber-only posts are not available through official API access:

- MVP can still track public posts/replies through the API.
- Subscriber-only content requires a separate user-approved ingestion route, such as manual export/import, only if permitted by X terms and the creator subscription terms.

## 3. Definitions

### Backfill

Backfill means importing historical posts before the live system starts watching for new posts.

For this project:

- Backfill window: 1 year
- Content type: original posts, authored replies, and quote posts
- Excluded content: retweets and replies from other people to the tracked user

X timeline endpoints can return up to the most recent 3,200 posts for a user timeline. If a tracked user posted more than 3,200 times in the last year, a full one-year backfill may require higher-tier access, search endpoints, or accepting partial history.

### Reference Price

The reference price is the market price recorded when a tracked user first mentions a given asset.

Recommended rule:

- Reference price = most recent available traded/quoted price at or before the timestamp of the first detected mention.

Examples:

- If the user first mentions `$SIVE` at 10:31 AM ET during regular hours, use the closest available quote/bar at or before 10:31 AM ET.
- If the user first mentions `$SIVE` after the market closes, use the latest available after-hours quote if the provider has it; otherwise use the latest regular-session close and mark the precision as delayed/daily.
- For crypto, use the closest available price at or before the post timestamp.

Every reference price should store a precision label:

- `tick`
- `1min_bar`
- `5min_bar`
- `15min_delayed`
- `daily_close`
- `manual`
- `unknown`

## 4. High-Level Architecture

```text
X API
  -> X Ingestion Worker
  -> Post Store
  -> Reply Context Resolver
  -> Asset Extraction Worker
  -> Asset Resolver
  -> Market Data Worker
  -> Thesis Update Worker
  -> Dashboard API
  -> Local Web Dashboard
```

Recommended stack:

- Backend API: Python + FastAPI
- Worker system: RQ or Celery
- Scheduler: APScheduler or Celery Beat
- Database: PostgreSQL
- Optional time-series extension: TimescaleDB
- Cache/job broker: Redis
- Frontend: Next.js + React
- Local orchestration: Docker Compose
- Thesis synthesis: local deterministic baseline plus an external adapter contract. OpenClaw can later run the LLM reasoning step without storing a separate model API credential inside this app.

Why this stack:

- Python is strong for financial data, ingestion, and LLM workflows.
- FastAPI gives typed API contracts and clean OpenAPI docs.
- Postgres is reliable for relational data and auditability.
- Redis plus workers keeps ingestion and summarization out of the request path.
- Next.js gives a richer local dashboard than Streamlit while leaving Streamlit open as a later quick-analysis layer.

## 5. Data Flow

### 5.1 Add A Tracked User

1. User enters an X handle in the dashboard.
2. Backend resolves handle to X user ID.
3. Backend saves tracked user record.
4. Backfill job is created for the last 1 year.
5. Polling/streaming watch is enabled for that user.

### 5.2 Historical Backfill

1. Fetch user timeline with replies included.
2. Page backward until:
   - 1-year start date is reached, or
   - API result cap is reached, or
   - rate/cost limit stops the job.
3. Store each post idempotently by X post ID.
4. For replies, fetch parent post context when available.
5. Enqueue asset extraction for each stored post.

### 5.3 Ongoing Ingestion

Use both polling and streaming where available:

- Polling with `since_id` is the reliable baseline.
- Filtered stream can reduce latency but should not be the only source of truth.

Recommended schedule:

- Poll each tracked user every 2-5 minutes.
- Run a daily reconciliation job to catch missed posts.
- Run a weekly compliance refresh to check for deleted/edited/unavailable posts.

### 5.4 Reply Context

For authored replies, store:

- The tracked user's reply text.
- The parent post ID.
- Parent author ID/handle if available.
- Parent post text if available and allowed.
- Conversation ID.

Reason:

- A reply like "exactly, this is why I think it rerates" is meaningless without the parent post.
- The thesis engine needs parent context to interpret whether the tracked user is agreeing, disagreeing, joking, correcting, or adding nuance.

Important distinction:

- We are not tracking every reply from others.
- We only fetch parent context for replies authored by the tracked user.

## 6. Data Model Draft

### tracked_users

- id
- x_user_id
- handle
- display_name
- active
- subscription_status_note
- created_at
- updated_at

### x_posts

- id
- x_post_id
- author_x_user_id
- text
- created_at_x
- fetched_at
- post_type: `post`, `reply`, `quote`, `retweet`
- conversation_id
- in_reply_to_post_id
- in_reply_to_user_id
- referenced_post_ids
- raw_json
- visibility: `public`, `subscriber_only`, `protected`, `unknown`
- availability_status: `available`, `deleted`, `private`, `unavailable`, `unknown`
- edit_history_ids

### x_post_context

- id
- child_x_post_id
- parent_x_post_id
- parent_author_x_user_id
- parent_author_handle
- parent_text
- fetched_at
- raw_json
- availability_status

### assets

- id
- symbol
- canonical_symbol
- asset_type: `us_stock`, `otc`, `global_equity`, `crypto`, `forex`, `commodity`, `unknown`
- exchange
- currency
- provider_primary
- provider_symbol
- active

### asset_mentions

- id
- x_post_id
- tracked_user_id
- asset_id
- mention_text
- mention_type: `cashtag`, `name`, `url_context`, `manual`
- confidence
- created_at_x

### user_asset_reference_prices

- id
- tracked_user_id
- asset_id
- first_mention_post_id
- first_mention_time
- reference_price
- reference_currency
- reference_source
- reference_precision
- current_price
- current_price_source
- current_price_updated_at
- return_since_reference

### market_prices

- id
- asset_id
- source
- timestamp
- open
- high
- low
- close
- price
- volume
- precision

### user_asset_theses

- id
- tracked_user_id
- asset_id
- current_version_id
- stance: `bullish`, `bearish`, `mixed`, `neutral`, `unclear`
- last_updated

### user_asset_thesis_versions

- id
- thesis_id
- version_number
- summary
- key_claims_json
- catalysts_json
- risks_json
- valuation_logic
- open_questions_json
- evidence_post_ids_json
- contradiction_post_ids_json
- generated_by_model
- prompt_version
- created_at

## 7. Market Data Strategy

The user wants broad coverage:

- US stocks
- OTC
- Global equities
- Crypto, mostly major coins

Free-tier data is acceptable because this is research, not execution.

Recommended provider layering:

1. Twelve Data or Alpha Vantage for broad global equity coverage and symbol search.
2. Alpaca for US equities and crypto where available.
3. CoinGecko or Coinbase for major crypto reference/current prices.
4. Optional later: Polygon.io or paid data if free providers become frustrating.

Provider abstraction:

```python
class MarketDataProvider:
    def search_symbol(query: str) -> list[AssetCandidate]: ...
    def get_price_at(symbol: str, timestamp: datetime) -> PricePoint: ...
    def get_latest_price(symbol: str) -> PricePoint: ...
```

Do not let dashboard/business logic depend directly on one provider's API shape.

## 8. Asset Resolution Rules

Cashtags are strong signals but not always enough.

Examples:

- `$BTC` likely maps to Bitcoin.
- `$TSLA` likely maps to Tesla common stock.
- `$SIVE` may require resolution depending on exchange and provider coverage.
- A bare word like "Apple" is ambiguous and should not be auto-linked unless context is strong.

Resolution process:

1. Detect cashtags with regex.
2. Search configured market-data providers.
3. If one high-confidence match exists, auto-link.
4. If multiple matches exist, mark as ambiguous.
5. Add a dashboard review queue for ambiguous symbols.
6. Let the user manually bind a ticker to the correct asset.

## 9. Thesis Engine Design

Thesis summaries are per tracked user and asset.

Example unit:

```text
@jrouldz + $SIVE
@aleabitoreddit + BTC
```

Each thesis should include:

- Current stance
- Short thesis summary
- Key claims
- Catalysts
- Risks
- Valuation or upside/downside logic
- What changed recently
- Evidence post IDs
- Contradictions or reversals
- Last updated timestamp

Update strategy:

1. New post/reply is ingested.
2. Asset mentions are extracted.
3. For each mentioned asset, retrieve existing thesis.
4. Retrieve relevant prior evidence posts for that user/asset.
5. Ask the configured synthesis adapter to update the thesis using structured JSON output.
6. Validate the JSON.
7. Save a new thesis version.

Do not feed a full year of all tweets into every prompt. Use retrieval:

- Existing thesis
- New post
- Parent reply context
- Most relevant prior posts for same user/asset
- Recent posts for same user/asset

## 10. Dashboard MVP

Main screen:

- Tracked-user dropdown
- Live authored feed
- Asset mention table
- Thesis detail panel
- Price performance panel

### Live Feed

For each post:

- Author
- Timestamp
- Text
- Reply indicator
- Parent context preview if reply
- Detected assets
- Processing status

### Asset Table

Columns:

- Asset
- Type
- First mentioned
- Reference price
- Current price
- Gain/loss since reference
- Mention count
- Last mention
- Current thesis stance

### Thesis Panel

Content:

- User
- Asset
- Current stance
- Summary
- Claims
- Catalysts
- Risks
- Evidence posts
- Thesis version history

### Admin/Settings

Controls:

- Add/remove tracked X user
- Start/stop backfill
- Retry failed ingestion jobs
- Review ambiguous assets
- Configure API keys
- View provider health

## 11. MVP Milestones

### Phase 0: Access And Feasibility Spike

Deliverables:

- X developer account created by user.
- X app credentials configured locally.
- OAuth user-context flow working.
- Handles resolved for @jrouldz and @aleabitoreddit.
- Sample public posts fetched.
- Sample replies fetched.
- Parent post context fetched for at least one reply.
- Subscriber-only content visibility tested.
- One-year backfill feasibility estimated.

Exit criteria:

- We know whether official API access can retrieve the required content.
- We know the likely X API cost/rate-limit profile.
- We know whether subscriber-only posts are in or out for MVP.

### Phase 1: Repo And Local Infrastructure

Deliverables:

- Private GitHub repo initialized.
- Docker Compose file for Postgres, Redis, API, worker, frontend.
- `.env.example` committed.
- Real `.env` ignored.
- Database migrations initialized.
- Health-check endpoint.

Exit criteria:

- App stack starts locally.
- Backend can connect to database and Redis.

### Phase 2: X Ingestion

Deliverables:

- Tracked user CRUD.
- Timeline backfill job.
- Polling job using `since_id`.
- Post dedupe by X post ID.
- Reply parent context fetching.
- Raw JSON retention.
- Basic compliance refresh job for edited/deleted/unavailable content.

Exit criteria:

- One tracked user can be backfilled.
- New posts are fetched automatically.
- Replies include parent context where available.

### Phase 3: Asset Detection And Price Baselines

Deliverables:

- Cashtag parser.
- Asset resolver.
- Ambiguous asset queue.
- Market data provider abstraction.
- First mention reference price logic.
- Current price refresh job.

Exit criteria:

- New post mentioning an asset creates an asset mention.
- First mention price is stored.
- Current price and return since reference update automatically.

### Phase 4: Dashboard MVP

Deliverables:

- Local web dashboard.
- User dropdown.
- Live feed.
- Asset table.
- Thesis panel placeholder.
- Job status/admin page.

Exit criteria:

- User can switch between @jrouldz and @aleabitoreddit.
- User can see posts/replies and detected assets.
- User can see reference/current price performance.

### Phase 5: Thesis Engine

Deliverables:

- Thesis schema.
- LLM prompt versioning.
- Structured JSON output validation.
- Incremental thesis updates.
- Evidence post citations.
- Thesis version history.

Exit criteria:

- Each user/asset pair has a living thesis.
- New relevant posts update the thesis without losing prior context.

### Phase 6: Reliability

Deliverables:

- Retry policies.
- Rate-limit handling.
- Cost tracking.
- Provider health checks.
- Database backup script.
- Mac mini restart recovery.
- Private deployment notes.

Exit criteria:

- System can run unattended for days.
- Failed jobs are visible and retryable.

## 12. Security And Privacy

Secrets:

- Store API keys in `.env`.
- Never commit `.env`.
- Use a password manager for long-lived credentials.

Data:

- Keep database local/private.
- Do not publish subscriber-only content.
- Do not expose dashboard publicly without authentication.
- Add a future auth gate if the dashboard is reachable outside localhost.

Compliance:

- Keep X content up to date.
- Remove or mark unavailable content when X indicates deletion/protection/unavailability.
- Do not redistribute X content as a downloadable dataset.
- Do not train/fine-tune a model on X content unless explicitly allowed by applicable terms.

## 13. Claude Certified Architect Study Notes

This project is a useful architecture exercise because it touches several production AI patterns.

### Lesson 1: Use LLMs Where They Add Judgment

Good LLM tasks:

- Summarizing a user's thesis.
- Detecting whether a reply expresses agreement, disagreement, or nuance.
- Extracting catalysts, risks, and claims from messy text.

Bad LLM tasks:

- Polling APIs.
- Calculating returns.
- Deduplicating posts.
- Maintaining rate limits.

Architect principle:

- Keep deterministic systems deterministic. Use the model for language judgment, not for basic control flow.

### Lesson 2: Design Tool Boundaries

Each external capability should be a tool-like module with a narrow contract:

- X ingestion tool
- Market data tool
- Asset resolver tool
- Thesis update tool
- Database repository layer

Architect principle:

- A good tool has clear inputs, clear outputs, explicit failure modes, and no hidden side effects.

### Lesson 3: Manage Context Deliberately

Naive design:

- Send every tweet from the past year into the prompt every time.

Better design:

- Store all posts.
- Retrieve only posts relevant to the current user/asset.
- Include the existing thesis.
- Include the new post and parent context.
- Include a compact set of high-signal prior evidence.

Architect principle:

- Context windows are budgets. Spend them on relevance, not volume.

### Lesson 4: Require Structured Outputs

The thesis engine should not return loose prose only. It should return validated JSON with required fields.

Architect principle:

- Production AI systems need parseable, testable outputs.

### Lesson 5: Preserve Provenance

Every thesis claim should link back to evidence post IDs.

Architect principle:

- Summaries without evidence are hard to trust, debug, or audit.

### Lesson 6: Build For Idempotency

The same post may be processed more than once because of retries, stream reconnects, or polling overlap.

Architect principle:

- Reprocessing the same event should not duplicate records or corrupt state.

### Lesson 7: Separate Online And Offline Paths

Online path:

- Dashboard reads already-processed data quickly.

Offline path:

- Workers ingest posts, fetch prices, and update theses asynchronously.

Architect principle:

- Keep slow and unreliable external APIs out of the user request path.

### Lesson 8: Evaluate AI Outputs

Create a small eval set:

- Known posts about known assets.
- Expected asset extraction.
- Expected stance.
- Expected key claims.

Architect principle:

- AI behavior should be evaluated with examples, not vibes.

## 14. Open Decisions

1. Which X API paid/credit level is acceptable after we estimate usage?
2. Which market data provider should be primary for MVP?
3. Resolved: include quote posts, exclude retweets.
4. Should media screenshots/images be parsed later with OCR?
5. Should thesis summaries include confidence scores?
6. Should the dashboard support manual notes from the user?
7. Should the first version use Claude specifically for summaries, or should the LLM layer be provider-agnostic?

## 15. Immediate Next Action

Start Phase 0.

Required from user:

- Create X developer access.
- Create an X app.
- Provide local credentials via `.env`, not chat.
- Confirmed: quote posts are included; retweets are excluded.

Engineering task after credentials exist:

- Build a small access-test script that authenticates, resolves the two handles, fetches recent posts/replies, fetches parent context for replies, and reports whether subscriber-only content appears through the official API.

Current implementation status:

- Added `.env.example` for local X credentials.
- Added `scripts/x_oauth_login.py` for OAuth 2.0 user-context login.
- Added `scripts/x_access_test.py` to resolve the two handles, fetch recent posts/replies/quote posts with retweets excluded, and inspect reply parent context.
- Added local SQLite storage under `.local/research_dashboard.db` for Phase 0/MVP ingestion. This keeps X content out of git while preserving a clear boundary that can later move to Postgres.
- Added `scripts/x_backfill.py` to resolve tracked users, fetch timeline pages with retweets excluded, store posts and reply/quote context, and extract baseline cashtag mentions.
- Extended `scripts/x_backfill.py` with `--until-covered` so the one-year baseline can page until the local DB actually reaches the cutoff instead of assuming a fixed page count is enough.
- Added `scripts/x_backfill_coverage.py` to audit oldest/newest captured authored posts per tracked user.
- Added `scripts/x_user_search_backfill.py` for broad full-archive search (`from:handle -is:retweet`) when the timeline endpoint exhausts before the desired coverage window.
- Added `scripts/x_symbol_search_backfill.py` for targeted full-archive/recent search by handle and ticker when a specific historical call needs verification.
- Added stale reference-price detection/rebuild support. When older mentions arrive after a reference price was already stored, the dashboard now treats the old reference as stale until `scripts/reference_price_backfill.py --refresh-stale` rebuilds it.
- Added `scripts/x_poll_once.py` as the continuous-ingestion primitive. It uses each tracked user's `last_seen_x_post_id` when available, stores new posts/context/mentions, and updates poll state.
- Added `scripts/dashboard_server.py` with a dependency-light local dashboard over the SQLite event store. It exposes JSON endpoints for summary/users/assets/posts/context and renders a first usable research feed.
- Added `backend/market_data.py` plus `scripts/reference_price_backfill.py` for first-mention reference price backfills. Major mapped crypto symbols use CoinGecko; other symbols use Twelve Data once `TWELVE_DATA_API_KEY` is configured.
- Added `backend/asset_resolution.py` plus `scripts/resolve_assets.py` to map extracted cashtags through OpenFIGI, store candidate matches, and mark symbols as `resolved`, `ambiguous`, or `unresolved`.
- Added Polygon, Alpaca IEX, Marketstack, Twelve Data, and CoinGecko provider routing behind a single normalized `PricePoint` contract.
- Added `scripts/current_price_refresh.py` for refreshing current/latest prices after reference prices exist.
- Added `scripts/manual_asset_override.py` for ticker cases where symbol context beats provider lookup. Current manual override: `$SIVE` uses provider symbol `SIVEF` for Sivers Semiconductors AB until a listed `$SIVE` ticker is available.
- Updated the dashboard asset list to show asset type, exchange, resolution status, confidence, provider source, precision, and price-quality fields.
- Polygon API key tested successfully on 2026-05-03. Saved first reference/current prices for `$SIVE`, `$CSIQ`, and `$SPCE`. Polygon free-tier backfills should use `--skip-latest --sleep-seconds 15`.
- Added `scripts/market_price_loop.py`, a throttled worker that backfills missing reference prices, refreshes current prices, writes service heartbeats, and records retry-delayed market data failures so one bad symbol does not block the queue.
- Added dormant EODHD integration behind `EODHD_API_KEY` for global/international end-of-day prices. EODHD symbols should be stored in provider format such as `AAPL.US`, `7203.TSE`, or another EODHD exchange suffix when manually overriding international assets.
- Added `backend/thesis_synthesis.py` and `scripts/thesis_update_loop.py`. The current thesis engine uses deterministic `local_extractive_v1` synthesis over recent authored posts and parent context, writes versioned thesis records, and runs as a background worker. This is the placeholder contract for a later OpenClaw-driven synthesis adapter.
- Added a dashboard asset review queue. Noisy symbols can now be hidden from pricing, thesis, and dashboard views, and manually bound symbols can be corrected from the local UI.
- Added `scripts/service_manager.py` for one-command status/start/stop/restart of the dashboard and worker processes.
- Added `scripts/supervisor.py` as a lightweight 24/7 process guard for a Mac mini or OpenClaw-managed runtime.
- Added `scripts/health_check.py` so local automation can verify services, dashboard HTTP health, and data counts with one command.
- Added `backend/thesis_contract.py`, `scripts/thesis_packet.py`, and `scripts/thesis_apply.py` so OpenClaw can receive a bounded evidence packet and write back validated structured thesis output without adding model credentials to this app.
- Added `scripts/asset_resolution_loop.py` and tightened cashtag parsing so malformed symbols such as `$LUNR-type` normalize to `$LUNR` instead of creating bad assets.

Phase 0 public access test results:

- App-only bearer token works for public X API requests.
- `@jrouldz` resolved to X user id `1361662997924610048`.
- `@jrouldz` recent timeline sample returned 19 posts with retweets excluded: 17 replies and 2 original posts.
- Reply parent context was available in the sampled `@jrouldz` replies.
- `@aleabitoreddit` resolved to X user id `1940360837547565056`.
- `@aleabitoreddit` recent timeline sample returned 20 posts with retweets excluded: 12 replies, 5 original posts, and 3 quote posts.
- Reply parent context was available in the sampled `@aleabitoreddit` replies.
- Subscriber-only visibility remains unknown because the current test used app-only bearer-token auth, not user-context auth from the subscribed account.

## 16. Sources Checked

- X API overview: https://docs.x.com/x-api
- X timelines: https://docs.x.com/x-api/posts/timelines
- X filtered stream: https://docs.x.com/x-api/posts/filtered-stream/introduction
- X pricing: https://docs.x.com/x-api/getting-started/pricing
- X developer policy: https://docs.x.com/developer-terms/policy
- Alpha Vantage docs: https://www.alphavantage.co/documentation/
- Twelve Data: https://twelvedata.com/
- Anthropic Claude Partner Network announcement: https://www.anthropic.com/news/claude-partner-network
- Claude Partner Network page: https://claude.com/partners
