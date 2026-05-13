# Financial Research Dashboard

Local-first financial research dashboard for tracking selected X users, linking their posts/replies/quote posts to market assets, recording first-mention reference prices, and maintaining per-user asset theses.

Start with Phase 0: verify official X API access before building the full dashboard.

The local MVP stores data in SQLite at `.local/research_dashboard.db`. Keep this local while subscription-only X access is being tested. A later migration to Postgres or Supabase is possible once the data/privacy model is settled.

## Phase 0 Setup

1. Create a virtual environment.

   Windows:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   macOS:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies.

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and fill in local credentials.

   Required for app-only/public API tests:

   ```env
   X_BEARER_TOKEN=
   X_API_KEY=
   X_API_KEY_SECRET=
   ```

   Required for user-context/subscriber visibility tests:

   ```env
   X_CLIENT_ID=
   X_CLIENT_SECRET=
   X_REDIRECT_URI=http://127.0.0.1:8000/auth/x/callback
   ```

   Optional market-data keys:

   ```env
   OPENFIGI_API_KEY=
   POLYGON_API_KEY=
   ALPACA_API_KEY=
   ALPACA_API_SECRET=
   MARKETSTACK_API_KEY=
   ALPHA_VANTAGE_API_KEY=
   EODHD_API_KEY=
   TWELVE_DATA_API_KEY=
   ```

   OpenFIGI can be used without a key at a lower rate limit. Polygon is the preferred free US/OTC historical reference source. EODHD is the preferred paid global/international EOD source. Alpaca is the preferred free US latest-price source using IEX-only data. Marketstack and Alpha Vantage are international/daily fallback options. CoinGecko works for mapped major crypto symbols without a key.

   Optional dashboard security settings:

   ```env
   DASHBOARD_HOST=127.0.0.1
   DASHBOARD_PORT=8000
   DASHBOARD_PUBLIC_MODE=false
   DASHBOARD_AUTH_USERNAME=admin
   DASHBOARD_AUTH_PASSWORD=
   DASHBOARD_ALLOW_MUTATIONS=
   ```

   Localhost mode can run without a password for private local use. Any public bind, such as `DASHBOARD_HOST=0.0.0.0`, requires `DASHBOARD_AUTH_PASSWORD`. Public/authenticated deployments are read-only by default unless `DASHBOARD_ALLOW_MUTATIONS=true` is explicitly set.

4. Run OAuth login to save a local user token.

   ```bash
   python scripts/x_oauth_login.py
   ```

   Open the printed URL, approve the app, and let the browser redirect to the local callback.

5. Run the access test.

   ```bash
   python scripts/x_access_test.py
   ```

The access test resolves `@jrouldz` and `@aleabitoreddit`, fetches recent authored posts/replies/quote posts while excluding retweets, checks reply parent context, and optionally tests a known subscriber-only post ID.

6. Backfill public timeline data into the local database.

   ```bash
   python scripts/x_backfill.py --pages 1 --sleep-seconds 1
   ```

   For a deeper one-year pull, increase `--pages` deliberately because X API usage may be billed under Pay Per Use.
   For the production research baseline, use coverage mode and a high page cap:

   ```bash
   python scripts/x_backfill.py --days 365 --pages 60 --until-covered --sleep-seconds 2
   python scripts/x_backfill_coverage.py --days 365
   ```

   `x_posts` stores every authored post returned by X, including posts without tickers. Retweets are excluded. Replies and quote posts are included, with parent/quoted context stored separately when X returns it.
   If the timeline endpoint exhausts before the coverage cutoff, use full-archive search:

   ```bash
   python scripts/x_user_search_backfill.py --handle aleabitoreddit --endpoint all --days 365 --pages 100 --until-covered --sleep-seconds 2
   ```

   If you need to verify a specific historical call, prefer a targeted search before a broad timeline crawl:

   ```bash
   python scripts/x_symbol_search_backfill.py --handle aleabitoreddit --symbols AXTI --endpoint all --days 365
   ```

   If older posts are added after reference prices already exist, rebuild stale references:

   ```bash
   python scripts/reference_price_backfill.py --refresh-stale --symbol AXTI --limit 1
   ```

   The local database is stored under `.local/`, which is ignored by git because it may contain X content.

7. Inspect local database counts and top extracted cashtags.

   ```bash
   python scripts/db_summary.py
   ```

8. Poll once for new posts.

   ```bash
   python scripts/x_poll_once.py
   ```

9. Run continuous polling.

   ```bash
   python scripts/x_poll_loop.py --interval-seconds 180
   ```

10. Serve the local dashboard.

   ```bash
   python scripts/dashboard_server.py --port 8000
   ```

   Open `http://127.0.0.1:8000`.

11. Backfill reference prices after adding a market data key.

   ```bash
   python scripts/resolve_assets.py --limit 50
   python scripts/reference_price_backfill.py --limit 25 --skip-latest --sleep-seconds 15
   ```

   Major crypto symbols use CoinGecko. US/OTC equities prefer Polygon, international EOD prefers EODHD when `EODHD_API_KEY` is set, current US prices prefer Alpaca IEX, and Marketstack/Alpha Vantage/Twelve Data remain fallback options.
   The `--skip-latest` and `--sleep-seconds 15` flags keep Polygon free-tier usage under the 5 calls/minute limit.

12. Refresh current/latest prices for existing reference records.

   ```bash
   python scripts/current_price_refresh.py --limit 50 --sleep-seconds 15
   ```

13. Run the market-price worker loop.

   ```bash
   python scripts/market_price_loop.py --cycles 0 --reference-limit 3 --current-limit 3 --sleep-seconds 15 --interval-seconds 900
   ```

   Use `--cycles 1` for a single validation pass. The loop records temporary failures in `market_data_failures` so one bad symbol does not block the queue.

14. Seed thesis records from collected evidence.

   ```bash
   python scripts/thesis_seed.py --limit 50
   ```

15. Run the thesis update worker.

   ```bash
   python scripts/thesis_update_loop.py --cycles 0 --limit 20 --candidate-limit 150 --evidence-limit 25 --interval-seconds 900
   ```

   This currently uses `local_extractive_v1`, a deterministic synthesis engine. It is designed to be replaced by an external synthesis adapter later without changing the dashboard or database contract. When this moves to OpenClaw, OpenClaw can run that synthesis step without storing a separate LLM API key inside this app.

16. Manage local services.

   ```bash
   python scripts/health_check.py
   python scripts/service_manager.py status
   python scripts/service_manager.py start
   python scripts/service_manager.py restart dashboard_server
   python scripts/service_manager.py stop
   ```

   The manager starts the dashboard, X poller, market-price worker, and thesis worker with PID files and logs under `.local/`.
   It also runs the asset-resolution worker so newly discovered cashtags are gradually mapped through OpenFIGI without manual intervention.

   To expose the dashboard beyond localhost, set an auth password first:

   ```env
   DASHBOARD_HOST=0.0.0.0
   DASHBOARD_PUBLIC_MODE=true
   DASHBOARD_AUTH_USERNAME=admin
   DASHBOARD_AUTH_PASSWORD=use-a-long-random-password
   DASHBOARD_ALLOW_MUTATIONS=false
   ```

   The dashboard protects all HTML/API routes with HTTP Basic auth in public mode and sends browser security headers. Use HTTPS at the hosting/proxy layer; Basic auth credentials must not cross the public internet over plain HTTP.

   For a 24/7 Mac mini or OpenClaw handoff, run the lightweight supervisor:

   ```bash
   python scripts/supervisor.py --interval-seconds 60
   ```

   The supervisor keeps the local services alive and restarts any process whose PID has exited.

Maintenance:

```bash
python -m unittest discover -s tests
python scripts/normalize_assets.py
python scripts/seed_asset_metadata.py
python scripts/backup_db.py
```

OpenClaw/Mac mini migration is covered in `OPENCLAW_MIGRATION.md`.

Rate-limit-aware asset resolution:

```bash
python scripts/resolve_assets.py --limit 20 --sleep-seconds 3
```

Asset review controls are also available in the local dashboard. Use them to hide noisy extracted symbols or manually bind a symbol to the provider ticker, exchange, currency, and asset type used by market-data workers.

Manual asset override example:

```bash
python scripts/manual_asset_override.py --symbol SIVE --provider-symbol SIVEF --asset-type otc --exchange US --currency USD --provider manual --name "Sivers Semiconductors AB"
```

Merge duplicate extracted assets:

```bash
python scripts/merge_assets.py --from-symbol SIVEF --into-symbol SIVE
```

EODHD global override example:

```bash
python scripts/manual_asset_override.py --symbol 7203 --provider-symbol 7203.TSE --asset-type global_equity --exchange TSE --currency JPY --provider manual --name "Toyota Motor Corp"
```

EODHD provider symbols should include the exchange suffix, such as `AAPL.US`, `7203.TSE`, or the suffix EODHD uses for the relevant listing.

OpenClaw thesis handoff:

```bash
python scripts/thesis_packet.py --handle aleabitoreddit --symbol SIVE --output .local/thesis_packet_sive.json
python scripts/thesis_apply.py --user-id 2 --asset-id 40 --input .local/thesis_result_sive.json --generated-by openclaw
```

`thesis_packet.py` exports the current thesis, evidence posts, parent context, and the required response schema. `thesis_apply.py` validates structured JSON and writes a new versioned thesis record.

## Current Scope Decision

- Include original posts.
- Include authored replies.
- Include quote posts.
- Exclude retweets.
- Fetch parent post context for authored replies when available.

## Local Operations Notes

Background process files live under `.local/`:

- `.local/dashboard_server.pid`
- `.local/x_poll_loop.pid`
- `.local/asset_resolution_loop.pid`
- `.local/market_price_loop.pid`
- `.local/thesis_update_loop.pid`
- `.local/x_poll_loop.log`
- `.local/asset_resolution_loop.log`
- `.local/market_price_loop.log`
- `.local/thesis_update_loop.log`
- `.local/*err.log`

Current worker commands:

```bash
python scripts/x_poll_loop.py --interval-seconds 180 --max-results 10
python scripts/asset_resolution_loop.py --cycles 0 --limit 5 --sleep-seconds 5 --interval-seconds 1800
python scripts/market_price_loop.py --cycles 0 --reference-limit 3 --current-limit 3 --sleep-seconds 15 --interval-seconds 900 --failure-retry-hours 24
python scripts/thesis_update_loop.py --cycles 0 --limit 20 --candidate-limit 150 --evidence-limit 25 --interval-seconds 900
```
