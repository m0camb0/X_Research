from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any


VALID_STANCES = {
    "bullish",
    "bearish",
    "mixed",
    "lean_bullish",
    "lean_bearish",
    "unclear",
}


THESIS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "stance",
        "summary",
        "key_claims",
        "catalysts",
        "risks",
        "valuation_logic",
        "open_questions",
        "evidence_post_ids",
        "contradiction_post_ids",
    ],
    "properties": {
        "stance": {"type": "string", "enum": sorted(VALID_STANCES)},
        "summary": {"type": "string"},
        "key_claims": {"type": "array", "items": {"type": "string"}},
        "catalysts": {"type": "array", "items": {"type": "string"}},
        "risks": {"type": "array", "items": {"type": "string"}},
        "valuation_logic": {"type": "string"},
        "open_questions": {"type": "array", "items": {"type": "string"}},
        "evidence_post_ids": {"type": "array", "items": {"type": "string"}},
        "contradiction_post_ids": {"type": "array", "items": {"type": "string"}},
    },
}


@dataclass(frozen=True)
class ThesisDraft:
    stance: str
    summary: str
    key_claims: list[str]
    catalysts: list[str]
    risks: list[str]
    valuation_logic: str
    open_questions: list[str]
    evidence_post_ids: list[str]
    contradiction_post_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_thesis_payload(raw: str | bytes | dict[str, Any]) -> ThesisDraft:
    if isinstance(raw, bytes):
        payload = json.loads(raw.decode("utf-8"))
    elif isinstance(raw, str):
        payload = json.loads(raw)
    else:
        payload = raw
    if not isinstance(payload, dict):
        raise ValueError("Thesis payload must be a JSON object.")

    stance = str(payload.get("stance") or "unclear").strip().lower()
    if stance not in VALID_STANCES:
        raise ValueError(f"Invalid thesis stance: {stance}")

    summary = str(payload.get("summary") or "").strip()
    if not summary:
        raise ValueError("Thesis summary is required.")

    return ThesisDraft(
        stance=stance,
        summary=summary,
        key_claims=_string_list(payload.get("key_claims")),
        catalysts=_string_list(payload.get("catalysts")),
        risks=_string_list(payload.get("risks")),
        valuation_logic=str(payload.get("valuation_logic") or "").strip(),
        open_questions=_string_list(payload.get("open_questions")),
        evidence_post_ids=_string_list(payload.get("evidence_post_ids")),
        contradiction_post_ids=_string_list(payload.get("contradiction_post_ids")),
    )


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array of strings.")
    output: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text:
            output.append(text)
    return output
