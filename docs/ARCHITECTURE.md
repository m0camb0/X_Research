# Architecture

X Research is a local-first research intelligence platform. The system favors private, auditable local storage over publishing raw X content or subscriber-derived data.

## System Map

```text
               +----------------------+
               | X API / Demo Loader  |
               +----------+-----------+
                          |
                          v
+----------------+   +----+----------------+   +-------------------+
| OAuth / tokens |-->| Ingestion Workers   |-->| SQLite Research DB |
+----------------+   +---------------------+   +---------+---------+
                                                        |
        +-----------------------------------------------+----------------------------------+
        |                                               |                                  |
        v                                               v                                  v
+-------------------+                         +--------------------+            +-------------------+
| Asset Extraction  |                         | Reply/Quote Context|            | Service Heartbeats|
+---------+---------+                         +--------------------+            +-------------------+
          |
          v
+-------------------+     +----------------------+     +-----------------------+
| Asset Resolution  |---->| Market Data Workers  |---->| Reference/Return Calc |
+-------------------+     +----------------------+     +-----------------------+
          |
          v
+---------------------------+     +---------------------------+
| Thesis Packet / Synthesis |---->| Evidence & Risk Guardrails|
+-------------+-------------+     +---------------------------+
              |
              v
       +--------------+
       | Dashboard UI |
       +--------------+
```

## Major Components

- `backend/x_auth.py`: OAuth helpers and local token handling.
- `backend/x_client.py`: X API client.
- `backend/x_ingestion.py`: post ingestion, context capture, and asset extraction flow.
- `backend/storage.py`: SQLite schema and persistence helpers.
- `backend/asset_extraction.py`: cashtag extraction from social text.
- `backend/asset_resolution.py`: provider symbol and asset metadata resolution.
- `backend/market_data.py`: reference/current price provider adapters.
- `backend/thesis_synthesis.py`: deterministic local thesis baseline.
- `backend/thesis_contract.py`: structured thesis validation contract.
- `backend/research_security.py`: prompt-injection, cyber-risk, and evidence-grounding guardrails for untrusted text.
- `scripts/dashboard_server.py`: local dashboard/API server.
- `scripts/service_manager.py`: worker process lifecycle management.
- `scripts/load_demo_data.py`: synthetic showcase data with no external API keys.

## Data Boundaries

- Source code is safe to commit.
- `.env`, `.local/`, SQLite databases, OAuth tokens, logs, backups, and raw private research exports are not safe to commit.
- Demo data is synthetic and safe for screenshots.
- Real X data should be treated as private research data unless separately cleared for publication.

## Portfolio Demo Flow

```bash
python scripts/load_demo_data.py --reset-demo-db
python scripts/dashboard_server.py --port 8000
```

Then capture screenshots of:

1. dashboard overview,
2. assets/mentions view,
3. thesis detail view,
4. service health/status view.

Store screenshots in `docs/assets/` before publishing the portfolio page.
