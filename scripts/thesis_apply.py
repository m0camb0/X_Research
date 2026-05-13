from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.storage import connect_db, initialize_database, upsert_thesis_version
from backend.thesis_contract import parse_thesis_payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Apply a structured external thesis synthesis result.")
    parser.add_argument("--user-id", type=int, required=True)
    parser.add_argument("--asset-id", type=int, required=True)
    parser.add_argument("--input", default="-", help="JSON file path, or - for stdin.")
    parser.add_argument("--generated-by", default="external_synthesis_adapter")
    parser.add_argument("--prompt-version", default="openclaw_v1")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def read_input(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8")


def main() -> int:
    args = parse_args()
    draft = parse_thesis_payload(read_input(args.input))
    if args.dry_run:
        print(f"Validated thesis payload stance={draft.stance} evidence={len(draft.evidence_post_ids)}")
        return 0

    with connect_db() as connection:
        initialize_database(connection)
        version_id = upsert_thesis_version(
            connection,
            tracked_user_id=args.user_id,
            asset_id=args.asset_id,
            stance=draft.stance,
            summary=draft.summary,
            key_claims=draft.key_claims,
            catalysts=draft.catalysts,
            risks=draft.risks,
            valuation_logic=draft.valuation_logic,
            open_questions=draft.open_questions,
            evidence_post_ids=draft.evidence_post_ids,
            contradiction_post_ids=draft.contradiction_post_ids,
            generated_by_model=args.generated_by,
            prompt_version=args.prompt_version,
        )
        connection.commit()

    print(f"Applied thesis version_id={version_id} user_id={args.user_id} asset_id={args.asset_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
