from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import (
    connect_db,
    get_evidence_post_ids,
    get_user_asset_pairs_for_thesis,
    initialize_database,
    summarize_database,
    upsert_thesis_version,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed placeholder thesis records for user/asset pairs.")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--evidence-limit", type=int, default=25)
    parser.add_argument("--refresh", action="store_true", help="Create a new seed version even when a thesis already exists.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    seeded = 0

    with connect_db() as connection:
        initialize_database(connection)
        rows = get_user_asset_pairs_for_thesis(connection, limit=args.limit)
        for row in rows:
            existing = connection.execute(
                """
                SELECT id
                FROM user_asset_theses
                WHERE tracked_user_id = ? AND asset_id = ?
                """,
                (row["tracked_user_id"], row["asset_id"]),
            ).fetchone()
            if existing and not args.refresh:
                continue

            evidence_post_ids = get_evidence_post_ids(
                connection,
                tracked_user_id=int(row["tracked_user_id"]),
                asset_id=int(row["asset_id"]),
                limit=args.evidence_limit,
            )
            mention_count = int(row["mention_count"])
            summary = (
                f"Seed thesis for @{row['handle']} and ${row['symbol']}. "
                f"The system has collected {mention_count} mention(s) and {len(evidence_post_ids)} evidence post id(s). "
                "A model-generated thesis has not been run yet."
            )
            upsert_thesis_version(
                connection,
                tracked_user_id=int(row["tracked_user_id"]),
                asset_id=int(row["asset_id"]),
                stance="unclear",
                summary=summary,
                key_claims=[],
                catalysts=[],
                risks=[],
                valuation_logic="",
                open_questions=["Run model thesis synthesis for this user/asset pair."],
                evidence_post_ids=evidence_post_ids,
                contradiction_post_ids=[],
                generated_by_model="system_seed",
                prompt_version="seed_v1",
            )
            seeded += 1
            print(f"seeded @{row['handle']} ${row['symbol']} with {len(evidence_post_ids)} evidence posts")

        connection.commit()
        summary = summarize_database(connection)

    print(f"\nSeeded thesis records: {seeded}")
    print("Database summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
