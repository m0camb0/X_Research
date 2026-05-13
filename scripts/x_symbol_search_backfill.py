from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.settings import TOKEN_PATH, load_settings
from backend.storage import (
    connect_db,
    finish_ingestion_run,
    initialize_database,
    start_ingestion_run,
    summarize_database,
    upsert_tracked_user,
)
from backend.x_client import XApiError, XClient
from backend.x_ingestion import store_timeline_payload


def load_user_access_token() -> str:
    if not TOKEN_PATH.exists():
        return ""
    tokens = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    return str(tokens.get("access_token", "")).strip()


def get_local_tracked_user(connection, *, handle: str):
    return connection.execute(
        """
        SELECT id, x_user_id, handle, display_name
        FROM tracked_users
        WHERE lower(handle) = lower(?)
        LIMIT 1
        """,
        (handle,),
    ).fetchone()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Targeted X search backfill for specific user/ticker pairs.")
    parser.add_argument("--handle", required=True, help="X handle without @, such as aleabitoreddit.")
    parser.add_argument("--symbols", required=True, help="Comma-separated ticker symbols, such as AXTI,SOI,SIVE.")
    parser.add_argument("--endpoint", choices=("all", "recent"), default="all", help="Use full-archive search when available.")
    parser.add_argument("--days", type=int, default=365, help="Search window in days.")
    parser.add_argument("--pages", type=int, default=10, help="Maximum search pages per symbol.")
    parser.add_argument("--max-results", type=int, default=100, help="Posts per search request.")
    parser.add_argument("--sleep-seconds", type=float, default=1.0, help="Pause between search pages.")
    parser.add_argument("--no-context-mentions", action="store_true", help="Do not extract mentions from reply/quote context.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = load_settings()
    token = load_user_access_token() or settings.x_bearer_token
    if not token:
        print("Missing token. Add X_BEARER_TOKEN to .env or run scripts/x_oauth_login.py first.")
        return 1

    handle = args.handle.strip().lstrip("@")
    symbols = [symbol.strip().lstrip("$").upper() for symbol in args.symbols.split(",") if symbol.strip()]
    if not symbols:
        print("No symbols provided.")
        return 1

    start_time = (datetime.now(UTC) - timedelta(days=args.days)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    client = XClient(bearer_token=token)

    with connect_db() as connection:
        initialize_database(connection)
        local_user = get_local_tracked_user(connection, handle=handle)
        if local_user:
            tracked_user_id = int(local_user["id"])
        else:
            resolved = client.resolve_username(handle)
            user = resolved.get("data") or {}
            if not user.get("id"):
                print(f"Could not resolve @{handle}: {resolved}")
                return 1
            tracked_user_id = upsert_tracked_user(connection, user)

        for symbol in symbols:
            query = f"from:{handle} ${symbol} -is:retweet"
            run_id = start_ingestion_run(connection, source="x_symbol_search_backfill", handle=handle)
            posts_seen = 0
            posts_saved = 0
            mentions_saved = 0
            status = "completed"
            notes = f"symbol={symbol}; endpoint={args.endpoint}"
            pagination_token = None

            print(f"\nSearching @{handle} ${symbol} from {start_time} via search/{args.endpoint}")
            try:
                for page in range(1, args.pages + 1):
                    payload = client.search_posts(
                        query,
                        endpoint=args.endpoint,
                        max_results=args.max_results,
                        pagination_token=pagination_token,
                        start_time=start_time,
                    )
                    seen, saved, mentions = store_timeline_payload(
                        connection,
                        tracked_user_id=tracked_user_id,
                        payload=payload,
                        include_context_mentions=not args.no_context_mentions,
                    )
                    connection.commit()

                    posts_seen += seen
                    posts_saved += saved
                    mentions_saved += mentions

                    meta = payload.get("meta") or {}
                    pagination_token = meta.get("next_token")
                    print(f"  page {page}: saw {seen}, saved/updated {saved}, mentions {mentions}")
                    if not pagination_token:
                        break
                    if args.sleep_seconds > 0:
                        time.sleep(args.sleep_seconds)
            except XApiError as error:
                status = "failed"
                notes = f"{notes}; {error}; body={error.body[:500]}"
                print(f"  failed ${symbol}: {error}")
                if error.body:
                    print(f"  body: {error.body[:500]}")
            finally:
                finish_ingestion_run(
                    connection,
                    run_id=run_id,
                    status=status,
                    posts_seen=posts_seen,
                    posts_saved=posts_saved,
                    notes=notes,
                )
                connection.commit()

            print(f"  done ${symbol}: saw {posts_seen}, saved/updated {posts_saved}, mentions {mentions_saved}")

        summary = summarize_database(connection)

    print("\nDatabase summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
