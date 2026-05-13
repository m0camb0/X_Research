from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.settings import load_settings
from backend.storage import connect_db
from backend.x_client import XClient
from backend.x_polling import get_x_access_token, parse_handles, poll_once


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Poll tracked X users once for new posts.")
    parser.add_argument("--max-results", type=int, default=20, help="Posts per timeline request.")
    parser.add_argument("--handles", default="", help="Comma-separated handles to ensure exist before polling.")
    parser.add_argument("--ignore-since-id", action="store_true", help="Fetch latest posts even if a last_seen id is stored.")
    return parser.parse_args()


def ensure_configured_users(connection, client: XClient, handles: tuple[str, ...]) -> None:
    for handle in handles:
        resolved = client.resolve_username(handle)
        user = resolved.get("data") or {}
        if user.get("id"):
            upsert_tracked_user(connection, user)


def main() -> int:
    args = parse_args()
    settings = load_settings()
    token = get_x_access_token(settings)
    if not token:
        print("Missing token. Add X_BEARER_TOKEN to .env or run scripts/x_oauth_login.py first.")
        return 1

    handles = parse_handles(args.handles or ",".join(settings.x_tracked_handles))
    client = XClient(bearer_token=token)

    with connect_db() as connection:
        result = poll_once(
            connection,
            client=client,
            handles=handles,
            max_results=args.max_results,
            ignore_since_id=args.ignore_since_id,
        )

    for user_result in result.users:
        print(
            f"@{user_result.handle}: {user_result.status}; "
            f"saw {user_result.posts_seen}, saved/updated {user_result.posts_saved}, mentions {user_result.mentions_saved}"
        )

    print("\nDatabase summary:")
    for key, value in result.summary.items():
        print(f"  {key}: {value}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
