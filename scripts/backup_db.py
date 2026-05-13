from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.settings import LOCAL_DIR
from backend.storage import DB_PATH


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a consistent SQLite backup of the research dashboard database.")
    parser.add_argument("--output-dir", default=str(LOCAL_DIR / "backups"), help="Directory for backup files.")
    parser.add_argument("--name", default="", help="Optional backup filename stem.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not DB_PATH.exists():
        print(f"Database does not exist: {DB_PATH}")
        return 1

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    stem = args.name.strip() or f"research_dashboard_{timestamp}"
    backup_path = output_dir / f"{stem}.db"
    manifest_path = output_dir / f"{stem}.manifest.json"

    source = sqlite3.connect(DB_PATH)
    try:
        destination = sqlite3.connect(backup_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()

    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "source": str(DB_PATH),
        "backup": str(backup_path),
        "bytes": backup_path.stat().st_size,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Backup written: {backup_path}")
    print(f"Manifest written: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
