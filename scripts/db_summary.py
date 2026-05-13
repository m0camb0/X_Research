from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import connect_db, initialize_database, summarize_database


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Print a small summary of the local research database.")
    parser.add_argument("--limit", type=int, default=20, help="Number of top assets/recent posts to show.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    with connect_db() as connection:
        initialize_database(connection)
        summary = summarize_database(connection)

        print("Database counts:")
        for key, value in summary.items():
            print(f"  {key}: {value}")

        print("\nTop assets by mention count:")
        rows = connection.execute(
            """
            SELECT assets.symbol, COUNT(*) AS mentions
            FROM assets
            JOIN asset_mentions ON assets.id = asset_mentions.asset_id
            WHERE assets.active = 1
            GROUP BY assets.symbol
            ORDER BY mentions DESC, assets.symbol
            LIMIT ?
            """,
            (args.limit,),
        ).fetchall()
        for row in rows:
            print(f"  {row['symbol']}: {row['mentions']}")

        print("\nRecent stored posts:")
        rows = connection.execute(
            """
            SELECT tracked_users.handle, x_posts.post_type, x_posts.x_post_id, x_posts.created_at_x, x_posts.text
            FROM x_posts
            JOIN tracked_users ON tracked_users.x_user_id = x_posts.author_x_user_id
            ORDER BY x_posts.created_at_x DESC
            LIMIT ?
            """,
            (args.limit,),
        ).fetchall()
        for row in rows:
            text = " ".join(str(row["text"]).split())
            print(f"  @{row['handle']} {row['post_type']} {row['x_post_id']} {row['created_at_x']}: {text[:120]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
