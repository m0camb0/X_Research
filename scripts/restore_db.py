from __future__ import annotations

import argparse
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import DB_PATH


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Restore the research dashboard SQLite database from a backup file.")
    parser.add_argument("--input", required=True, help="Path to a .db backup created by scripts/backup_db.py.")
    parser.add_argument("--force", action="store_true", help="Restore without prompting. Existing DB is still safety-backed-up.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    backup_path = Path(args.input)
    if not backup_path.exists():
        print(f"Backup file does not exist: {backup_path}")
        return 1

    if DB_PATH.exists() and not args.force:
        print(f"Refusing to overwrite existing DB without --force: {DB_PATH}")
        print("Existing DB will be safety-backed-up when --force is used.")
        return 1

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        safety_path = DB_PATH.with_name(f"{DB_PATH.stem}.before_restore_{timestamp}{DB_PATH.suffix}")
        shutil.copy2(DB_PATH, safety_path)
        print(f"Existing DB safety backup: {safety_path}")

    shutil.copy2(backup_path, DB_PATH)
    print(f"Restored {backup_path} -> {DB_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
