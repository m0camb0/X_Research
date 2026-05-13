from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import (
    connect_db,
    get_thesis_evidence_posts,
    get_user_asset_pairs_needing_thesis,
    initialize_database,
    summarize_database,
    upsert_service_heartbeat,
    upsert_thesis_version,
    utc_now,
)
from backend.thesis_synthesis import synthesize_local_thesis, thesis_is_stale


SERVICE_NAME = "thesis_update_loop"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update per-user/per-asset thesis summaries.")
    parser.add_argument("--cycles", type=int, default=1, help="Number of cycles to run. Use 0 to run forever.")
    parser.add_argument("--interval-seconds", type=float, default=900.0)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--candidate-limit", type=int, default=100)
    parser.add_argument("--evidence-limit", type=int, default=25)
    parser.add_argument("--user-id", type=int, default=0)
    parser.add_argument("--asset-id", type=int, default=0)
    parser.add_argument("--symbol", default="")
    parser.add_argument("--include-fresh", action="store_true", help="Regenerate even if there is no new evidence.")
    parser.add_argument("--sleep-seconds", type=float, default=0.0)
    return parser.parse_args()


def row_dict(row) -> dict:
    return {key: row[key] for key in row.keys()}


def run_cycle(
    connection,
    args: argparse.Namespace,
    cycle_number: int,
    *,
    write_heartbeat: bool,
) -> dict[str, int]:
    print(f"\nThesis cycle {cycle_number}", flush=True)
    rows = get_user_asset_pairs_needing_thesis(connection, limit=args.candidate_limit)
    if args.user_id:
        rows = [row for row in rows if int(row["tracked_user_id"]) == args.user_id]
    if args.asset_id:
        rows = [row for row in rows if int(row["asset_id"]) == args.asset_id]
    if args.symbol:
        wanted = args.symbol.strip().lstrip("$").upper()
        rows = [row for row in rows if str(row["symbol"]).upper() == wanted]

    updated = 0
    skipped = 0
    for row in rows:
        if updated >= args.limit:
            break

        if not args.include_fresh and not thesis_is_stale(
            latest_mention_at=row["last_mentioned_at"],
            thesis_last_updated=row["thesis_last_updated"],
            generated_by_model=row["generated_by_model"],
        ):
            skipped += 1
            continue

        evidence_rows = [
            row_dict(evidence_row)
            for evidence_row in get_thesis_evidence_posts(
                connection,
                tracked_user_id=int(row["tracked_user_id"]),
                asset_id=int(row["asset_id"]),
                limit=args.evidence_limit,
            )
        ]
        draft = synthesize_local_thesis(
            handle=str(row["handle"]),
            symbol=str(row["symbol"]),
            evidence_rows=evidence_rows,
            mention_count=int(row["mention_count"]),
            first_mentioned_at=row["first_mentioned_at"],
            last_mentioned_at=row["last_mentioned_at"],
        )
        version_id = upsert_thesis_version(
            connection,
            tracked_user_id=int(row["tracked_user_id"]),
            asset_id=int(row["asset_id"]),
            stance=draft.stance,
            summary=draft.summary,
            key_claims=draft.key_claims,
            catalysts=draft.catalysts,
            risks=draft.risks,
            valuation_logic=draft.valuation_logic,
            open_questions=draft.open_questions,
            evidence_post_ids=draft.evidence_post_ids,
            contradiction_post_ids=draft.contradiction_post_ids,
            generated_by_model="local_extractive_v1",
            prompt_version="local_extractive_v1",
        )
        connection.commit()
        updated += 1
        print(
            f"  thesis updated: @{row['handle']} ${row['symbol']} "
            f"stance={draft.stance} version_id={version_id}",
            flush=True,
        )
        if args.sleep_seconds > 0:
            time.sleep(args.sleep_seconds)

    summary = {"updated": updated, "skipped": skipped}
    if write_heartbeat:
        upsert_service_heartbeat(connection, name=SERVICE_NAME, status="running", metadata=summary)
        connection.commit()
    print(f"  cycle summary: {summary}", flush=True)
    return summary


def main() -> int:
    args = parse_args()
    started_at = utc_now()
    write_heartbeat = args.cycles == 0

    with connect_db() as connection:
        initialize_database(connection)
        if write_heartbeat:
            upsert_service_heartbeat(
                connection,
                name=SERVICE_NAME,
                status="running",
                last_started_at=started_at,
                metadata={"limit": args.limit, "evidence_limit": args.evidence_limit},
            )
            connection.commit()

        cycle_number = 0
        try:
            while args.cycles == 0 or cycle_number < args.cycles:
                cycle_number += 1
                run_cycle(connection, args, cycle_number, write_heartbeat=write_heartbeat)
                if args.cycles == 0 or cycle_number < args.cycles:
                    time.sleep(args.interval_seconds)

            if write_heartbeat:
                upsert_service_heartbeat(
                    connection,
                    name=SERVICE_NAME,
                    status="stopped",
                    metadata={"cycles": cycle_number, "summary": summarize_database(connection)},
                )
                connection.commit()
        except KeyboardInterrupt:
            if write_heartbeat:
                upsert_service_heartbeat(connection, name=SERVICE_NAME, status="stopped", metadata={"cycles": cycle_number})
                connection.commit()
        except Exception as error:
            if write_heartbeat:
                upsert_service_heartbeat(
                    connection,
                    name=SERVICE_NAME,
                    status="error",
                    last_error=str(error),
                    metadata={"cycles": cycle_number},
                )
                connection.commit()
            raise

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
