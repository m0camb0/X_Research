from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import connect_db, initialize_database, merge_asset_records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Merge one extracted asset into another canonical dashboard asset.")
    parser.add_argument("--from-symbol", required=True, help="Symbol to merge away, such as SIVEF.")
    parser.add_argument("--into-symbol", required=True, help="Symbol to keep, such as SIVE.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    old_symbol = args.from_symbol.strip().lstrip("$").upper()
    canonical_symbol = args.into_symbol.strip().lstrip("$").upper()
    with connect_db() as connection:
        initialize_database(connection)
        old = connection.execute("SELECT id FROM assets WHERE symbol = ?", (old_symbol,)).fetchone()
        canonical = connection.execute("SELECT id FROM assets WHERE symbol = ?", (canonical_symbol,)).fetchone()
        if old is None:
            print(f"No asset found for ${old_symbol}.")
            return 1
        if canonical is None:
            print(f"No asset found for ${canonical_symbol}.")
            return 1
        merge_asset_records(
            connection,
            old_asset_id=int(old["id"]),
            canonical_asset_id=int(canonical["id"]),
        )
        connection.commit()

    print(f"Merged ${old_symbol} into ${canonical_symbol}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
