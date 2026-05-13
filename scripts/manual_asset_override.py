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
    initialize_database,
    manual_bind_asset,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manually bind an extracted symbol to the intended market asset.")
    parser.add_argument("--symbol", required=True, help="Extracted dashboard symbol, such as SIVE.")
    parser.add_argument("--provider-symbol", required=True, help="Ticker to send to market-data providers, such as SIVEF.")
    parser.add_argument("--asset-type", default="unknown", help="us_stock, otc, global_equity, crypto, or unknown.")
    parser.add_argument("--exchange", default="")
    parser.add_argument("--currency", default="USD")
    parser.add_argument("--provider", default="manual")
    parser.add_argument("--name", default="")
    parser.add_argument("--confidence", type=float, default=1.0)
    parser.add_argument("--note", default="")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    symbol = args.symbol.strip().lstrip("$").upper()
    provider_symbol = args.provider_symbol.strip().lstrip("$").upper()

    with connect_db() as connection:
        initialize_database(connection)
        row = connection.execute("SELECT id FROM assets WHERE symbol = ?", (symbol,)).fetchone()
        if row is None:
            print(f"No asset found for ${symbol}.")
            return 1

        asset_id = int(row["id"])
        manual_bind_asset(
            connection,
            asset_id=asset_id,
            asset_type=args.asset_type,
            exchange=args.exchange,
            currency=args.currency,
            provider_symbol=provider_symbol,
            instrument_name=args.name,
            provider=args.provider,
            confidence=args.confidence,
            note=args.note,
        )
        connection.commit()

    print(f"Manually bound ${symbol} -> {provider_symbol} ({args.name or args.asset_type})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
