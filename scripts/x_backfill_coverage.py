from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import connect_db, initialize_database


def parse_x_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Show local X backfill coverage for tracked users.")
    parser.add_argument("--days", type=int, default=365, help="Required history window.")
    parser.add_argument("--account-creation-grace-hours", type=float, default=24.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cutoff_at = (datetime.now(UTC) - timedelta(days=args.days)).replace(microsecond=0)
    print(f"Required cutoff: {cutoff_at.isoformat()}")

    with connect_db() as connection:
        initialize_database(connection)
        rows = connection.execute(
            """
            SELECT
                tracked_users.handle,
                tracked_users.x_user_id,
                tracked_users.x_account_created_at,
                MIN(x_posts.created_at_x) AS oldest_post,
                MAX(x_posts.created_at_x) AS newest_post,
                COUNT(x_posts.id) AS post_count
            FROM tracked_users
            LEFT JOIN x_posts
                ON x_posts.author_x_user_id = tracked_users.x_user_id
            WHERE tracked_users.active = 1
            GROUP BY tracked_users.id
            ORDER BY tracked_users.handle
            """
        ).fetchall()

    for row in rows:
        oldest = row["oldest_post"] or ""
        account_created_at = parse_x_datetime(row["x_account_created_at"])
        effective_cutoff_at = max(value for value in [cutoff_at, account_created_at] if value is not None)
        oldest_at = parse_x_datetime(oldest)
        near_account_creation = bool(
            oldest_at
            and account_created_at
            and oldest_at <= account_created_at + timedelta(hours=args.account_creation_grace_hours)
        )
        covered = bool(oldest_at and (oldest_at <= effective_cutoff_at or near_account_creation))
        status = "covered" if covered else "not covered"
        note = "; note=starts near account creation" if near_account_creation else ""
        print(
            f"@{row['handle']}: {status}; posts={row['post_count']}; "
            f"oldest={oldest or 'none'}; newest={row['newest_post'] or 'none'}; "
            f"effective_cutoff={effective_cutoff_at.isoformat()}{note}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
