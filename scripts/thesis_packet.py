from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.dashboard_repository import get_thesis
from backend.storage import connect_db, get_thesis_evidence_posts, initialize_database
from backend.thesis_contract import THESIS_RESPONSE_SCHEMA


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export an OpenClaw-ready thesis synthesis packet.")
    parser.add_argument("--user-id", type=int, default=0)
    parser.add_argument("--asset-id", type=int, default=0)
    parser.add_argument("--handle", default="")
    parser.add_argument("--symbol", default="")
    parser.add_argument("--evidence-limit", type=int, default=25)
    parser.add_argument("--output", default="", help="Optional JSON output path. Defaults to stdout.")
    return parser.parse_args()


def row_dict(row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def resolve_pair(connection, args: argparse.Namespace) -> tuple[int, int, str, str]:
    if args.user_id and args.asset_id:
        row = connection.execute(
            """
            SELECT tracked_users.id AS user_id, assets.id AS asset_id, tracked_users.handle, assets.symbol
            FROM tracked_users
            JOIN asset_mentions ON asset_mentions.tracked_user_id = tracked_users.id
            JOIN assets ON assets.id = asset_mentions.asset_id
            WHERE tracked_users.id = ?
                AND assets.id = ?
            GROUP BY tracked_users.id, assets.id
            """,
            (args.user_id, args.asset_id),
        ).fetchone()
    else:
        handle = args.handle.strip().lstrip("@")
        symbol = args.symbol.strip().lstrip("$").upper()
        if not handle or not symbol:
            raise SystemExit("Provide --user-id and --asset-id, or --handle and --symbol.")
        row = connection.execute(
            """
            SELECT tracked_users.id AS user_id, assets.id AS asset_id, tracked_users.handle, assets.symbol
            FROM tracked_users
            JOIN asset_mentions ON asset_mentions.tracked_user_id = tracked_users.id
            JOIN assets ON assets.id = asset_mentions.asset_id
            WHERE tracked_users.handle = ?
                AND assets.symbol = ?
            GROUP BY tracked_users.id, assets.id
            """,
            (handle, symbol),
        ).fetchone()
    if row is None:
        raise SystemExit("No matching tracked user/asset pair found.")
    return int(row["user_id"]), int(row["asset_id"]), str(row["handle"]), str(row["symbol"])


def main() -> int:
    args = parse_args()
    with connect_db() as connection:
        initialize_database(connection)
        user_id, asset_id, handle, symbol = resolve_pair(connection, args)
        evidence = [
            row_dict(row)
            for row in get_thesis_evidence_posts(
                connection,
                tracked_user_id=user_id,
                asset_id=asset_id,
                limit=args.evidence_limit,
            )
        ]
        current_thesis = get_thesis(connection, tracked_user_id=user_id, asset_id=asset_id)
        packet = {
            "task": (
                "Update the per-user investment thesis for this asset using only the provided evidence. "
                "Preserve uncertainty, call out contradictions, and return JSON matching response_schema."
            ),
            "pair": {
                "tracked_user_id": user_id,
                "asset_id": asset_id,
                "handle": handle,
                "symbol": symbol,
            },
            "response_schema": THESIS_RESPONSE_SCHEMA,
            "current_thesis": current_thesis,
            "evidence_posts": evidence,
        }

    payload = json.dumps(packet, ensure_ascii=False, indent=2)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
