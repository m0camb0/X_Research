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

from backend.market_data import MarketDataError, MarketDataProviderConfig, MarketDataRouter
from backend.settings import load_settings
from backend.storage import (
    connect_db,
    get_user_asset_reference_prices_for_current_refresh,
    initialize_database,
    summarize_database,
    update_reference_current_price,
    upsert_market_price,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh current prices for saved first-mention references.")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--symbol", default="", help="Optional dashboard symbol to refresh, such as AXTI.")
    parser.add_argument("--symbols", default="", help="Comma-separated dashboard symbols to refresh, such as AXTI,SIVE.")
    parser.add_argument("--include-unresolved", action="store_true", help="Also try ambiguous/unresolved symbols.")
    parser.add_argument("--sleep-seconds", type=float, default=0.0, help="Delay between rows for free-tier rate limits.")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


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
        wanted_symbols = {
            symbol.strip().lstrip("$").upper()
            for symbol in (args.symbols or args.symbol).split(",")
            if symbol.strip()
        }
        fetch_limit = max(args.limit * 10, 500) if wanted_symbols else args.limit
        rows = get_user_asset_reference_prices_for_current_refresh(connection, limit=fetch_limit)
        if wanted_symbols:
            rows = [row for row in rows if str(row["symbol"]).upper() in wanted_symbols]
        if not args.include_unresolved:
            rows = [row for row in rows if str(row["resolution_status"] or "").lower() == "resolved"]
        rows = rows[: args.limit]
        if not rows:
            print("No reference prices found to refresh.")
            return 0

        refreshed = 0
        skipped = 0
        for row in rows:
            asset = {key: row[key] for key in row.keys()}
            label = f"@{row['handle']} ${row['symbol']}"
            try:
                latest = router.get_latest_price(asset)
                if latest is None:
                    skipped += 1
                    print(f"  skipped: {label}: no latest price returned")
                    continue
                reference_price = float(row["reference_price"])
                return_since_reference = (latest.price - reference_price) / reference_price if reference_price else None
                if args.dry_run:
                    suffix = f", return {return_since_reference * 100:.1f}%" if return_since_reference is not None else ""
                    print(f"  dry-run: {label} latest {latest.price:.4f} via {latest.source}{suffix}")
                    refreshed += 1
                    continue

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
                connection.commit()
                print(f"  refreshed: {label} latest {latest.price:.4f} {latest.currency} via {latest.source}")
                refreshed += 1
            except (MarketDataError, ValueError) as error:
                skipped += 1
                print(f"  skipped: {label}: {error}")
            finally:
                if args.sleep_seconds > 0:
                    time.sleep(args.sleep_seconds)

        summary = summarize_database(connection)

    print(f"\nCurrent price run: refreshed={refreshed}, skipped={skipped}")
    print("Database summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
