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

from backend.asset_resolution import AssetResolutionError, OpenFigiResolver
from backend.settings import load_settings
from backend.storage import (
    connect_db,
    get_assets_needing_resolution,
    initialize_database,
    replace_asset_resolution_candidates,
    summarize_database,
    update_asset_resolution,
    upsert_service_heartbeat,
    utc_now,
)


SERVICE_NAME = "asset_resolution_loop"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Continuously resolve newly extracted cashtags.")
    parser.add_argument("--cycles", type=int, default=1, help="Number of cycles to run. Use 0 to run forever.")
    parser.add_argument("--interval-seconds", type=float, default=1800.0)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--sleep-seconds", type=float, default=5.0)
    parser.add_argument("--include-ambiguous", action="store_true")
    parser.add_argument("--all", action="store_true", help="Re-resolve assets that already have a status.")
    return parser.parse_args()


def save_result(connection, *, asset_id: int, result) -> None:
    candidates = [candidate.to_dict() for candidate in result.candidates]
    primary = result.primary
    replace_asset_resolution_candidates(connection, asset_id=asset_id, candidates=candidates)
    update_asset_resolution(
        connection,
        asset_id=asset_id,
        status=result.status,
        source=result.source,
        confidence=primary.confidence if primary else None,
        asset_type=primary.asset_type if primary else "unknown",
        exchange=primary.exchange if primary else None,
        currency=primary.currency if primary else None,
        provider_primary=primary.provider if primary else None,
        provider_symbol=primary.provider_symbol if primary else None,
        figi=primary.figi if primary else None,
        composite_figi=primary.composite_figi if primary else None,
        share_class_figi=primary.share_class_figi if primary else None,
        instrument_name=primary.instrument_name if primary else None,
        mic_code=primary.mic_code if primary else None,
        country=primary.country if primary else None,
        raw_json=result.raw,
    )


def run_cycle(
    connection,
    resolver: OpenFigiResolver,
    args: argparse.Namespace,
    cycle: int,
    *,
    write_heartbeat: bool,
) -> dict[str, int]:
    print(f"\nAsset resolution cycle {cycle}", flush=True)
    rows = get_assets_needing_resolution(
        connection,
        limit=args.limit,
        include_resolved=args.all,
        include_ambiguous=args.include_ambiguous,
    )
    summary = {"resolved": 0, "ambiguous": 0, "unresolved": 0, "failed": 0, "rate_limited": 0}
    for row in rows:
        symbol = str(row["symbol"]).upper()
        try:
            result = resolver.resolve(symbol)
            save_result(connection, asset_id=int(row["id"]), result=result)
            connection.commit()
            if result.status == "resolved":
                summary["resolved"] += 1
            elif result.status == "ambiguous":
                summary["ambiguous"] += 1
            else:
                summary["unresolved"] += 1
            primary = result.primary
            top = f" -> {primary.provider_symbol} {primary.exchange} {primary.instrument_name}" if primary else ""
            print(f"  saved: {symbol}: {result.status}{top}", flush=True)
        except AssetResolutionError as error:
            summary["failed"] += 1
            print(f"  failed: {symbol}: {error}", flush=True)
            if "429" in str(error):
                summary["rate_limited"] += 1
                print("  stopping cycle after provider rate limit.", flush=True)
                break
        finally:
            if args.sleep_seconds > 0:
                time.sleep(args.sleep_seconds)

    if write_heartbeat:
        upsert_service_heartbeat(connection, name=SERVICE_NAME, status="running", metadata=summary)
        connection.commit()
    print(f"  cycle summary: {summary}", flush=True)
    return summary


def main() -> int:
    args = parse_args()
    settings = load_settings()
    resolver = OpenFigiResolver(settings.openfigi_api_key)
    started_at = utc_now()
    cycle = 0
    write_heartbeat = args.cycles == 0

    with connect_db() as connection:
        initialize_database(connection)
        if write_heartbeat:
            upsert_service_heartbeat(
                connection,
                name=SERVICE_NAME,
                status="running",
                last_started_at=started_at,
                metadata={"limit": args.limit, "sleep_seconds": args.sleep_seconds},
            )
            connection.commit()

        try:
            while args.cycles == 0 or cycle < args.cycles:
                cycle += 1
                run_cycle(connection, resolver, args, cycle, write_heartbeat=write_heartbeat)
                if args.cycles == 0 or cycle < args.cycles:
                    time.sleep(args.interval_seconds)
            if write_heartbeat:
                upsert_service_heartbeat(
                    connection,
                    name=SERVICE_NAME,
                    status="stopped",
                    metadata={"cycles": cycle, "summary": summarize_database(connection)},
                )
                connection.commit()
        except KeyboardInterrupt:
            if write_heartbeat:
                upsert_service_heartbeat(connection, name=SERVICE_NAME, status="stopped", metadata={"cycles": cycle})
                connection.commit()
        except Exception as error:
            if write_heartbeat:
                upsert_service_heartbeat(
                    connection,
                    name=SERVICE_NAME,
                    status="error",
                    last_error=str(error),
                    metadata={"cycles": cycle},
                )
                connection.commit()
            raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
