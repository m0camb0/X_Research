from __future__ import annotations

import re
from dataclasses import dataclass


CASHTAG_RE = re.compile(r"(?<![A-Za-z0-9_])\$([A-Za-z][A-Za-z0-9.]{0,14})(?![A-Za-z0-9_])")


@dataclass(frozen=True)
class ExtractedAssetMention:
    symbol: str
    mention_text: str
    mention_type: str
    confidence: float


def extract_cashtags(text: str, *, confidence: float = 0.95) -> list[ExtractedAssetMention]:
    seen: set[str] = set()
    mentions: list[ExtractedAssetMention] = []

    for match in CASHTAG_RE.finditer(text or ""):
        raw_symbol = match.group(1).rstrip(".")
        if not raw_symbol:
            continue
        symbol = raw_symbol.upper()
        if symbol in seen:
            continue
        seen.add(symbol)
        mentions.append(
            ExtractedAssetMention(
                symbol=symbol,
                mention_text=f"${raw_symbol}",
                mention_type="cashtag",
                confidence=confidence,
            )
        )

    return mentions
