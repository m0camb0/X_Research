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
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Resolve extracted cashtags to canonical market assets.")
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--all", action="store_true", help="Re-resolve assets that already have a status.")
    parser.add_argument("--include-ambiguous", action="store_true", help="Retry symbols already marked ambiguous.")
    parser.add_argument("--sleep-seconds", type=float, default=0.0, help="Pause between provider requests.")
    parser.add_argument("--continue-on-rate-limit", action="store_true", help="Keep going after provider 429 responses.")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = load_settings()
    resolver = OpenFigiResolver(settings.openfigi_api_key)

    with connect_db() as connection:
        initialize_database(connection)
        rows = get_assets_needing_resolution(
            connection,
            limit=args.limit,
            include_resolved=args.all,
            include_ambiguous=args.include_ambiguous,
        )
        if not rows:
            print("No assets need resolution.")
            return 0

        resolved = 0
        ambiguous = 0
        unresolved = 0
        failed = 0

        for row in rows:
            symbol = str(row["symbol"]).upper()
            try:
                result = resolver.resolve(symbol)
                candidates = [candidate.to_dict() for candidate in result.candidates]
                primary = result.primary
                if args.dry_run:
                    top = f" -> {primary.provider_symbol} {primary.exchange} {primary.instrument_name}" if primary else ""
                    print(f"  {symbol}: {result.status}{top}")
                else:
                    replace_asset_resolution_candidates(
                        connection,
                        asset_id=int(row["id"]),
                        candidates=candidates,
                    )
                    update_asset_resolution(
                        connection,
                        asset_id=int(row["id"]),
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
                    connection.commit()
                    top = f" -> {primary.provider_symbol} {primary.exchange} {primary.instrument_name}" if primary else ""
                    print(f"  saved: {symbol}: {result.status}{top}")

                if result.status == "resolved":
                    resolved += 1
                elif result.status == "ambiguous":
                    ambiguous += 1
                else:
                    unresolved += 1
            except AssetResolutionError as error:
                failed += 1
                print(f"  failed: {symbol}: {error}")
                if "429" in str(error) and not args.continue_on_rate_limit:
                    print("  stopping early after provider rate limit; rerun later or use --sleep-seconds.")
                    break

            if args.sleep_seconds > 0:
                time.sleep(args.sleep_seconds)

        summary = summarize_database(connection)

    print(
        "\nAsset resolution run: "
        f"resolved={resolved}, ambiguous={ambiguous}, unresolved={unresolved}, failed={failed}"
    )
    print("Database summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
