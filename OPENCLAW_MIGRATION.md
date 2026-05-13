# OpenClaw Migration Runbook

This project is ready to move as a local-first app. The code should move through a private GitHub repository. The SQLite database and `.env` secrets should move as private machine artifacts, not as committed files.

## Current Architecture

- Code repository: Python scripts and backend modules.
- Local database: `.local/research_dashboard.db`
- Secrets: `.env`
- Dashboard: `http://127.0.0.1:8000`
- Service manager: `python scripts/service_manager.py`
- Health check: `python scripts/health_check.py`

The app does not need a built-in LLM API key. OpenClaw can own the thesis synthesis step by reading thesis packets and writing validated thesis JSON back into the database.

## Migration Checklist

1. Create a private GitHub repository.

   ```bash
   git init
   git add .
   git status
   git commit -m "Initial financial research dashboard"
   git branch -M main
   git remote add origin <private-repo-url>
   git push -u origin main
   ```

   Confirm `.env` and `.local/` are not staged. They are intentionally ignored.

2. Create a DB backup on the current machine.

   ```bash
   python scripts/backup_db.py
   ```

   The backup will be written under `.local/backups/`.

3. Move these private artifacts to the OpenClaw/Mac mini host:

   - `.env`
   - latest `.local/backups/*.db`
   - optional `.local/x_tokens.json` if OAuth user-context access was completed and you want to reuse the token

4. Clone the private repo on the OpenClaw/Mac mini host.

   ```bash
   git clone <private-repo-url>
   cd <repo-folder>
   ```

5. Create a Python environment and install dependencies.

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

6. Copy `.env` into the repo root on the OpenClaw/Mac mini host.

   Required keys:

   ```env
   X_BEARER_TOKEN=
   X_API_KEY=
   X_API_KEY_SECRET=
   POLYGON_API_KEY=
   X_TRACKED_HANDLES=jrouldz,aleabitoreddit
   ```

   Optional but recommended later:

   ```env
   EODHD_API_KEY=
   ALPACA_API_KEY=
   ALPACA_API_SECRET=
   ```

7. Restore the database backup.

   ```bash
   python scripts/restore_db.py --input /path/to/research_dashboard_YYYYMMDDTHHMMSSZ.db --force
   ```

8. Validate the installation.

   ```bash
   python -m unittest discover -s tests
   python scripts/health_check.py
   python scripts/x_backfill_coverage.py --days 365
   ```

9. Start local services.

   ```bash
   python scripts/service_manager.py start
   python scripts/service_manager.py status
   ```

10. Open the dashboard.

   ```text
   http://127.0.0.1:8000
   ```

## OpenClaw Operating Loop

Give OpenClaw this recurring operating prompt for normal maintenance:

```text
You are operating the financial research dashboard repo.
First run `python scripts/health_check.py --review-warning-threshold 100`.
If X credits are available, keep `x_poll_loop` running. If X returns CreditsDepleted, stop only `x_poll_loop` and leave other services running.
Run `python scripts/x_backfill_coverage.py --days 365` and report any user that is not covered.
Resolve high-mention assets first, using manual overrides only when the symbol identity is clear from evidence.
Rebuild stale reference prices after older posts are added.
Regenerate stale theses after reference repair and asset resolution.
Never print `.env`, API keys, OAuth tokens, or subscriber-only text in logs or summaries.
```

## Thesis Workflow For OpenClaw

The app already supports an external synthesis handoff.

1. Export a packet:

   ```bash
   python scripts/thesis_packet.py --handle aleabitoreddit --symbol AXTI --output .local/thesis_packet_AXTI.json
   ```

2. OpenClaw reads the packet and writes JSON that matches the schema in the packet.

3. Apply the thesis:

   ```bash
   python scripts/thesis_apply.py --user-id <id> --asset-id <id> --input .local/thesis_result_AXTI.json --generated-by openclaw
   ```

For batch operation, OpenClaw should prioritize:

- high mention count
- stale thesis
- resolved asset
- valid reference price
- first-captured date covered by the user's source coverage window

## Routine Commands

Status:

```bash
python scripts/service_manager.py status
python scripts/health_check.py --review-warning-threshold 100
python scripts/x_backfill_coverage.py --days 365
```

Backups:

```bash
python scripts/backup_db.py
```

Backfill a user through full-archive search:

```bash
python scripts/x_user_search_backfill.py --handle jrouldz --endpoint all --days 365 --pages 100 --until-covered --sleep-seconds 2
```

Repair stale reference prices:

```bash
python scripts/reference_price_backfill.py --refresh-stale --limit 25 --skip-latest --sleep-seconds 15
python scripts/current_price_refresh.py --limit 25 --sleep-seconds 15
```

Asset cleanup:

```bash
python scripts/resolve_assets.py --limit 20 --sleep-seconds 3
python scripts/manual_asset_override.py --symbol SIVE --provider-symbol SIVEF --asset-type otc --exchange US --currency USD --provider manual --name "Sivers Semiconductors AB"
python scripts/merge_assets.py --from-symbol SIVEF --into-symbol SIVE
```

## Launch On Boot

For first OpenClaw migration, manual service start is enough:

```bash
python scripts/service_manager.py start
```

For a Mac mini that should run unattended, use the supervisor:

```bash
python scripts/supervisor.py --interval-seconds 60
```

After the migration is stable, add a `launchd` plist that runs the supervisor from the repo directory with the virtualenv Python. Keep stdout/stderr under `.local/`.

## Current Data Caveats

- `@aleabitoreddit` is covered from account creation on X.
- `@jrouldz` still needs more full-archive search, but X credits depleted during the run.
- Many newly discovered symbols need resolution after the archive pull.
- Existing local theses may need regeneration because they were created before the full archive data existed.
- SQLite is the right local system of record for now. Supabase/Postgres should wait until privacy and subscriber-content handling are settled.
