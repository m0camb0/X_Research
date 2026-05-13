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


def parse_x_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def oldest_authored_post_at(connection, *, author_x_user_id: str) -> datetime | None:
    row = connection.execute(
        """
        SELECT MIN(created_at_x) AS oldest
        FROM x_posts
        WHERE author_x_user_id = ?
        """,
        (author_x_user_id,),
    ).fetchone()
    return parse_x_datetime(row["oldest"] if row else None)


def get_local_tracked_user(connection, *, handle: str):
    return connection.execute(
        """
        SELECT id, x_user_id, handle, display_name, x_account_created_at
        FROM tracked_users
        WHERE lower(handle) = lower(?)
        LIMIT 1
        """,
        (handle,),
    ).fetchone()


def load_user_access_token() -> str:
    if not TOKEN_PATH.exists():
        return ""
    tokens = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    return str(tokens.get("access_token", "")).strip()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill tracked X users into the local database.")
    parser.add_argument("--pages", type=int, default=1, help="Maximum timeline pages per handle.")
    parser.add_argument("--max-results", type=int, default=100, help="Posts per timeline request. X allows up to 100.")
    parser.add_argument("--days", type=int, default=365, help="Backfill window in days.")
    parser.add_argument("--handles", default="", help="Comma-separated handle override.")
    parser.add_argument("--sleep-seconds", type=float, default=1.0, help="Pause between timeline pages.")
    parser.add_argument(
        "--until-covered",
        action="store_true",
        help="Keep paging until the local DB has at least one authored post at or before the cutoff, or the page cap/API stops.",
    )
    parser.add_argument("--no-context-mentions", action="store_true", help="Do not extract lower-confidence mentions from parent/quoted context.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = load_settings()
    token = load_user_access_token() or settings.x_bearer_token
    if not token:
        print("Missing token. Add X_BEARER_TOKEN to .env or run scripts/x_oauth_login.py first.")
        return 1

    handles = tuple(
        handle.strip().lstrip("@")
        for handle in (args.handles or ",".join(settings.x_tracked_handles)).split(",")
        if handle.strip()
    )
    if not handles:
        print("No handles configured.")
        return 1

    cutoff_at = (datetime.now(UTC) - timedelta(days=args.days)).replace(microsecond=0)
    start_time = cutoff_at.isoformat().replace("+00:00", "Z")
    client = XClient(bearer_token=token)

    with connect_db() as connection:
        initialize_database(connection)

        for handle in handles:
            run_id = start_ingestion_run(connection, source="x_timeline_backfill", handle=handle)
            posts_seen = 0
            posts_saved = 0
            mentions_saved = 0
            status = "completed"
            notes = ""

            try:
                local_user = get_local_tracked_user(connection, handle=handle)
                if local_user:
                    user = {
                        "id": str(local_user["x_user_id"]),
                        "username": str(local_user["handle"]),
                        "name": str(local_user["display_name"] or local_user["handle"]),
                    }
                    tracked_user_id = int(local_user["id"])
                else:
                    resolved = client.resolve_username(handle)
                    user = resolved.get("data") or {}
                    if not user.get("id"):
                        raise RuntimeError(f"Could not resolve @{handle}: {resolved}")
                    tracked_user_id = upsert_tracked_user(connection, user)
                pagination_token = None

                print(f"\nBackfilling @{handle} from {start_time}")
                for page in range(1, args.pages + 1):
                    payload = client.fetch_user_timeline(
                        str(user["id"]),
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
                    oldest_at = oldest_authored_post_at(connection, author_x_user_id=str(user["id"]))
                    coverage = oldest_at.isoformat() if oldest_at else "none"
                    print(f"  page {page}: saw {seen}, saved/updated {saved}, mentions {mentions}, oldest_db={coverage}")

                    if args.until_covered and oldest_at and oldest_at <= cutoff_at:
                        print(f"  coverage reached for @{handle}: oldest_db={oldest_at.isoformat()} cutoff={cutoff_at.isoformat()}")
                        break
                    if not pagination_token:
                        break
                    if args.sleep_seconds > 0:
                        time.sleep(args.sleep_seconds)

                oldest_at = oldest_authored_post_at(connection, author_x_user_id=str(user["id"]))
                coverage_note = oldest_at.isoformat() if oldest_at else ""
                notes = f"asset_mentions_saved={mentions_saved}; oldest_db={coverage_note}; cutoff={cutoff_at.isoformat()}"
                print(f"  done @{handle}: saw {posts_seen}, saved/updated {posts_saved}, mentions {mentions_saved}")
            except (XApiError, RuntimeError) as error:
                status = "failed"
                notes = str(error)
                print(f"  failed @{handle}: {error}")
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

        summary = summarize_database(connection)

    print("\nDatabase summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
