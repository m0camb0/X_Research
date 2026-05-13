from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import connect_db, initialize_database, merge_asset_records, utc_now


def normalize_symbol(symbol: str) -> str:
    return symbol.upper().split("-", 1)[0].rstrip("._")


def main() -> int:
    changed = 0
    with connect_db() as connection:
        initialize_database(connection)
        assets = connection.execute("SELECT id, symbol FROM assets ORDER BY id").fetchall()
        for asset in assets:
            symbol = str(asset["symbol"])
            normalized = normalize_symbol(symbol)
            if normalized == symbol:
                continue

            canonical = connection.execute("SELECT id FROM assets WHERE symbol = ?", (normalized,)).fetchone()
            if canonical:
                merge_asset_records(connection, old_asset_id=int(asset["id"]), canonical_asset_id=int(canonical["id"]))
                print(f"merged ${symbol} -> ${normalized}")
            else:
                connection.execute(
                    """
                    UPDATE assets
                    SET symbol = ?, canonical_symbol = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (normalized, normalized, utc_now(), asset["id"]),
                )
                print(f"renamed ${symbol} -> ${normalized}")
            changed += 1
        connection.commit()

    print(f"Normalized assets: {changed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
