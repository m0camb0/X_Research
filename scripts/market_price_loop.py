from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.market_data import MarketDataError, MarketDataProviderConfig, MarketDataRouter, PricePoint
from backend.settings import load_settings
from backend.storage import (
    clear_market_data_failure,
    connect_db,
    get_user_asset_pairs_missing_reference,
    get_user_asset_reference_prices_for_current_refresh,
    initialize_database,
    record_market_data_failure,
    summarize_database,
    update_reference_current_price,
    upsert_market_price,
    upsert_reference_price,
    upsert_service_heartbeat,
)


SERVICE_NAME = "market_price_loop"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Continuously backfill reference prices and refresh current prices.")
    parser.add_argument("--cycles", type=int, default=1, help="Number of cycles to run. Use 0 to run forever.")
    parser.add_argument("--interval-seconds", type=float, default=900.0)
    parser.add_argument("--reference-limit", type=int, default=3)
    parser.add_argument("--current-limit", type=int, default=3)
    parser.add_argument("--sleep-seconds", type=float, default=15.0)
    parser.add_argument("--failure-retry-hours", type=float, default=24.0)
    parser.add_argument("--include-unresolved", action="store_true")
    parser.add_argument("--skip-current", action="store_true")
    return parser.parse_args()


def make_router() -> MarketDataRouter:
    settings = load_settings()
    return MarketDataRouter(
        MarketDataProviderConfig(
            polygon_api_key=settings.polygon_api_key,
            alpaca_api_key=settings.alpaca_api_key,
            alpaca_api_secret=settings.alpaca_api_secret,
            marketstack_api_key=settings.marketstack_api_key,
            alpha_vantage_api_key=settings.alpha_vantage_api_key,
            eodhd_api_key=settings.eodhd_api_key,
            twelve_data_api_key=settings.twelve_data_api_key,
        )
    )


def retry_after(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


def row_dict(row) -> dict:
    return {key: row[key] for key in row.keys()}


def save_reference(
    connection,
    *,
    row,
    reference: PricePoint,
    latest: PricePoint | None,
) -> None:
    upsert_reference_price(
        connection,
        tracked_user_id=int(row["tracked_user_id"]),
        asset_id=int(row["asset_id"]),
        first_mention_post_id=str(row["first_mention_post_id"]),
        first_mention_time=str(row["first_mention_time"]),
        reference_price=reference.price,
        reference_currency=reference.currency,
        reference_source=reference.source,
        reference_precision=reference.precision,
        reference_observed_at=reference.observed_at,
        current_price=latest.price if latest else None,
        current_price_source=latest.source if latest else None,
        current_price_updated_at=latest.observed_at if latest else None,
        raw_json=reference.raw,
    )
    upsert_market_price(
        connection,
        asset_id=int(row["asset_id"]),
        source=reference.source,
        timestamp=reference.observed_at,
        precision=reference.precision,
        price=reference.price,
        close=reference.price,
        raw_json=reference.raw,
    )
    if latest:
        upsert_market_price(
            connection,
            asset_id=int(row["asset_id"]),
            source=latest.source,
            timestamp=latest.observed_at,
            precision=latest.precision,
            price=latest.price,
            raw_json=latest.raw,
        )
    clear_market_data_failure(
        connection,
        tracked_user_id=int(row["tracked_user_id"]),
        asset_id=int(row["asset_id"]),
        operation="reference_price",
    )


def run_reference_backfill(connection, router: MarketDataRouter, args: argparse.Namespace) -> tuple[int, int]:
    if args.reference_limit <= 0:
        return 0, 0

    fetch_limit = max(args.reference_limit * 5, 100) if not args.include_unresolved else args.reference_limit
    rows = get_user_asset_pairs_missing_reference(connection, limit=fetch_limit)
    if not args.include_unresolved:
        rows = [row for row in rows if str(row["resolution_status"] or "").lower() == "resolved"]
    rows = rows[: args.reference_limit]

    saved = 0
    skipped = 0
    for row in rows:
        label = f"@{row['handle']} ${row['symbol']}"
        asset = row_dict(row)
        try:
            reference = router.get_reference_price(asset, str(row["first_mention_time"]))
            save_reference(connection, row=row, reference=reference, latest=None)
            connection.commit()
            saved += 1
            print(f"  reference saved: {label} {reference.price:.4f} {reference.currency} via {reference.source}", flush=True)
        except MarketDataError as error:
            skipped += 1
            record_market_data_failure(
                connection,
                tracked_user_id=int(row["tracked_user_id"]),
                asset_id=int(row["asset_id"]),
                operation="reference_price",
                provider_symbol=str(row["provider_symbol"] or row["symbol"]),
                error=str(error),
                retry_after_at=retry_after(args.failure_retry_hours),
            )
            connection.commit()
            print(f"  reference skipped: {label}: {error}", flush=True)
        finally:
            if args.sleep_seconds > 0:
                time.sleep(args.sleep_seconds)
    return saved, skipped


def run_current_refresh(connection, router: MarketDataRouter, args: argparse.Namespace) -> tuple[int, int]:
    if args.skip_current or args.current_limit <= 0:
        return 0, 0

    rows = get_user_asset_reference_prices_for_current_refresh(connection, limit=max(args.current_limit * 2, args.current_limit))
    if not args.include_unresolved:
        rows = [row for row in rows if str(row["resolution_status"] or "").lower() == "resolved"]
    rows = rows[: args.current_limit]

    refreshed = 0
    skipped = 0
    for row in rows:
        label = f"@{row['handle']} ${row['symbol']}"
        asset = row_dict(row)
        try:
            latest = router.get_latest_price(asset)
            if latest is None:
                raise MarketDataError("No latest price returned.")
            update_reference_current_price(
                connection,
                tracked_user_id=int(row["tracked_user_id"]),
                asset_id=int(row["asset_id"]),
                current_price=latest.price,
                current_price_source=latest.source,
                current_price_updated_at=latest.observed_at,
            )
            upsert_market_price(
                connection,
                asset_id=int(row["asset_id"]),
                source=latest.source,
                timestamp=latest.observed_at,
                precision=latest.precision,
                price=latest.price,
                raw_json=latest.raw,
            )
            clear_market_data_failure(
                connection,
                tracked_user_id=int(row["tracked_user_id"]),
                asset_id=int(row["asset_id"]),
                operation="current_price",
            )
            connection.commit()
            refreshed += 1
            print(f"  current refreshed: {label} {latest.price:.4f} {latest.currency} via {latest.source}", flush=True)
        except MarketDataError as error:
            skipped += 1
            record_market_data_failure(
                connection,
                tracked_user_id=int(row["tracked_user_id"]),
                asset_id=int(row["asset_id"]),
                operation="current_price",
                provider_symbol=str(row["provider_symbol"] or row["symbol"]),
                error=str(error),
                retry_after_at=retry_after(args.failure_retry_hours),
            )
            connection.commit()
            print(f"  current skipped: {label}: {error}", flush=True)
        finally:
            if args.sleep_seconds > 0:
                time.sleep(args.sleep_seconds)
    return refreshed, skipped


def run_cycle(
    connection,
    router: MarketDataRouter,
    args: argparse.Namespace,
    cycle_number: int,
    *,
    write_heartbeat: bool,
) -> dict[str, int]:
    print(f"\nMarket price cycle {cycle_number}", flush=True)
    reference_saved, reference_skipped = run_reference_backfill(connection, router, args)
    current_refreshed, current_skipped = run_current_refresh(connection, router, args)
    summary = {
        "reference_saved": reference_saved,
        "reference_skipped": reference_skipped,
        "current_refreshed": current_refreshed,
        "current_skipped": current_skipped,
    }
    if write_heartbeat:
        upsert_service_heartbeat(connection, name=SERVICE_NAME, status="running", metadata=summary)
        connection.commit()
    print(f"  cycle summary: {summary}", flush=True)
    return summary


def main() -> int:
    args = parse_args()
    router = make_router()
    started_at = datetime.now(UTC).isoformat()
    write_heartbeat = args.cycles == 0

    with connect_db() as connection:
        initialize_database(connection)
        if write_heartbeat:
            upsert_service_heartbeat(connection, name=SERVICE_NAME, status="running", last_started_at=started_at)
            connection.commit()

        cycle_number = 0
        try:
            while args.cycles == 0 or cycle_number < args.cycles:
                cycle_number += 1
                run_cycle(connection, router, args, cycle_number, write_heartbeat=write_heartbeat)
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
