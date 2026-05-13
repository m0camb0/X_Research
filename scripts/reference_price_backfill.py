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

from backend.market_data import MarketDataError, MarketDataProviderConfig, MarketDataRouter, PricePoint
from backend.settings import load_settings
from backend.storage import (
    connect_db,
    get_user_asset_pairs_missing_reference,
    get_user_asset_pairs_stale_reference,
    initialize_database,
    summarize_database,
    upsert_market_price,
    upsert_reference_price,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill first-mention reference prices.")
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--symbol", default="", help="Optional dashboard symbol to backfill first, such as SIVE.")
    parser.add_argument("--symbols", default="", help="Comma-separated dashboard symbols to backfill, such as SIVE,AXTI.")
    parser.add_argument("--include-unresolved", action="store_true", help="Also try ambiguous/unresolved symbols.")
    parser.add_argument("--refresh-stale", action="store_true", help="Reprice pairs whose stored reference is newer than the earliest captured mention.")
    parser.add_argument("--skip-latest", action="store_true", help="Only fetch first-mention reference prices.")
    parser.add_argument("--sleep-seconds", type=float, default=0.0, help="Delay between saved/skipped rows for free-tier rate limits.")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def save_price(
    *,
    row,
    reference: PricePoint,
    latest: PricePoint | None,
    dry_run: bool,
) -> None:
    if dry_run:
        current = f", latest {latest.price:.4f}" if latest else ""
        print(f"  dry-run: @{row['handle']} ${row['symbol']} ref {reference.price:.4f}{current}")
        return


def main() -> int:
    args = parse_args()
    settings = load_settings()
    router = MarketDataRouter(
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

    with connect_db() as connection:
        initialize_database(connection)
        fetch_limit = max(args.limit * 5, 100) if not args.include_unresolved else args.limit
        wanted_symbols = {
            symbol.strip().lstrip("$").upper()
            for symbol in (args.symbols or args.symbol).split(",")
            if symbol.strip()
        }
        if wanted_symbols:
            fetch_limit = max(fetch_limit, 500)
        if args.refresh_stale:
            rows = get_user_asset_pairs_stale_reference(connection, limit=fetch_limit)
        else:
            rows = get_user_asset_pairs_missing_reference(connection, limit=fetch_limit)
        if wanted_symbols:
            rows = [row for row in rows if str(row["symbol"]).upper() in wanted_symbols]
        if not args.include_unresolved:
            rows = [row for row in rows if str(row["resolution_status"] or "").lower() == "resolved"]
        rows = rows[: args.limit]
        if not rows:
            print("No missing reference prices.")
            return 0

        saved = 0
        skipped = 0
        for row in rows:
            label = f"@{row['handle']} ${row['symbol']}"
            asset = {key: row[key] for key in row.keys()}
            try:
                reference = router.get_reference_price(asset, str(row["first_mention_time"]))
                latest = None if args.skip_latest else router.get_latest_price(asset)

                save_price(row=row, reference=reference, latest=latest, dry_run=args.dry_run)
                if not args.dry_run:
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
                    connection.commit()
                    print(f"  saved: {label} ref {reference.price:.4f} {reference.currency} via {reference.source}")
                saved += 1
            except MarketDataError as error:
                skipped += 1
                print(f"  skipped: {label}: {error}")
            finally:
                if args.sleep_seconds > 0:
                    time.sleep(args.sleep_seconds)

        summary = summarize_database(connection)

    print(f"\nReference price run: saved={saved}, skipped={skipped}")
    print("Database summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
