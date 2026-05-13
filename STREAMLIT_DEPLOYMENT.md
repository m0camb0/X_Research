# Streamlit Deployment Notes

This project is safe to upload to GitHub only as code. Do not commit local data, credentials, OAuth tokens, logs, or database backups.

## Current Status

- The dashboard is currently a local-first Python HTTP app, not a native Streamlit app.
- The local dashboard binds to `127.0.0.1` by default. Public binds require dashboard auth.
- Public/authenticated dashboard deployments are read-only by default.
- The SQLite database lives at `.local/research_dashboard.db` and may contain private or subscription-derived X content.
- Background workers poll X, resolve assets, refresh prices, and update thesis summaries. Streamlit Community Cloud is not designed for always-on background workers.

## Safe GitHub Upload

The repository should include:

- `backend/`
- `scripts/`
- `tests/`
- `README.md`
- `requirements.txt`
- `.env.example`
- documentation files

The repository must not include:

- `.env`
- `.local/`
- `.local/research_dashboard.db`
- `.local/x_tokens.json`
- `.local/backups/`
- logs, PID files, caches, or virtual environments
- any raw exports containing private X/subscriber content

## Streamlit Secrets

For Streamlit Cloud, add credentials in the app's Secrets UI, not in GitHub.

Required or optional secret names mirror `.env.example`:

```toml
X_BEARER_TOKEN = ""
X_API_KEY = ""
X_API_KEY_SECRET = ""
X_CLIENT_ID = ""
X_CLIENT_SECRET = ""
POLYGON_API_KEY = ""
OPENFIGI_API_KEY = ""
ALPACA_API_KEY = ""
ALPACA_API_SECRET = ""
MARKETSTACK_API_KEY = ""
ALPHA_VANTAGE_API_KEY = ""
EODHD_API_KEY = ""
TWELVE_DATA_API_KEY = ""
DASHBOARD_PUBLIC_MODE = "true"
DASHBOARD_AUTH_USERNAME = "admin"
DASHBOARD_AUTH_PASSWORD = "use-a-long-random-password"
DASHBOARD_ALLOW_MUTATIONS = "false"
```

Do not commit `.streamlit/secrets.toml`. It is ignored by git.

## Recommended Production Shape

For a real Streamlit deployment, use this order:

1. Keep the GitHub repository private.
2. Add a native `streamlit_app.py` dashboard entrypoint.
3. Move persistence from local SQLite to Supabase/Postgres before relying on Streamlit Cloud.
4. Run X ingestion and market-data refreshes outside Streamlit, such as on the Mac mini, OpenClaw, GitHub Actions, or another scheduled worker.
5. Add app-level access control before exposing private thesis/post data to anyone else.

## Dashboard Auth

The current Python dashboard uses HTTP Basic auth when either:

- `DASHBOARD_PUBLIC_MODE=true`
- `DASHBOARD_AUTH_PASSWORD` is set
- the server binds outside localhost, such as `--host 0.0.0.0`

For public sharing:

```env
DASHBOARD_HOST=0.0.0.0
DASHBOARD_PUBLIC_MODE=true
DASHBOARD_AUTH_USERNAME=admin
DASHBOARD_AUTH_PASSWORD=use-a-long-random-password
DASHBOARD_ALLOW_MUTATIONS=false
```

Keep `DASHBOARD_ALLOW_MUTATIONS=false` for viewers. Turn it on only for a trusted admin deployment.

HTTP Basic auth must sit behind HTTPS in production. If the host or proxy cannot provide HTTPS, do not share the app over the public internet.

## Security Rule

Treat the local database as private research data. It should move between machines as an encrypted/private artifact, not through GitHub.
