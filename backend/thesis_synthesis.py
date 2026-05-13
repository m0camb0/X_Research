from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from backend.thesis_contract import ThesisDraft


BULLISH_TERMS = {
    "bullish",
    "buy",
    "hold",
    "holding",
    "invested",
    "long",
    "upside",
    "rerate",
    "breakout",
    "winner",
    "beat",
    "strong",
    "undervalued",
    "tailwind",
    "scale",
    "growth",
    "positive",
    "moat",
    "accumulate",
    "designed in",
    "benefit",
    "support",
    "insulated",
    "entry",
}

BEARISH_TERMS = {
    "bearish",
    "short position",
    "short seller",
    "shorting",
    "sell",
    "risk",
    "downside",
    "weak",
    "miss",
    "dilution",
    "bad",
    "avoid",
    "negative",
    "designed out",
    "fraud",
    "bankrupt",
    "concern",
}

CATALYST_TERMS = {
    "nasdaq",
    "listing",
    "scale",
    "partnership",
    "customer",
    "design win",
    "capacity",
    "production",
    "funding",
    "approval",
    "launch",
    "earnings",
    "guidance",
    "margin",
    "revenue",
    "order",
}

VALUATION_TERMS = {
    "valuation",
    "multiple",
    "eps",
    "revenue",
    "margin",
    "upside",
    "downside",
    "target",
    "market cap",
    "cash flow",
    "fcf",
}


def synthesize_local_thesis(
    *,
    handle: str,
    symbol: str,
    evidence_rows: list[dict[str, Any]],
    mention_count: int,
    first_mentioned_at: str | None,
    last_mentioned_at: str | None,
) -> ThesisDraft:
    evidence = [_normalize_evidence(row) for row in evidence_rows]
    evidence = [row for row in evidence if row["text"]]

    bullish_score = _score_terms(evidence, BULLISH_TERMS)
    bearish_score = _score_terms(evidence, BEARISH_TERMS)
    stance = _classify_stance(bullish_score, bearish_score)

    key_claims = _select_sentences(evidence, symbol=symbol, limit=5)
    catalysts = _select_sentences(evidence, terms=CATALYST_TERMS, limit=4)
    risks = _select_sentences(evidence, terms=BEARISH_TERMS, limit=4)
    valuation_sentences = _select_sentences(evidence, terms=VALUATION_TERMS, limit=3)
    valuation_logic = " ".join(valuation_sentences)

    evidence_post_ids = _unique([str(row["x_post_id"]) for row in evidence])[:25]
    contradiction_post_ids = _contradiction_ids(evidence, stance)
    open_questions = _open_questions(symbol=symbol, evidence=evidence, stance=stance)

    date_range = _date_range(first_mentioned_at, last_mentioned_at)
    summary = (
        f"@{handle}'s current ${symbol} thesis is {stance}. "
        f"The system has collected {mention_count} mention(s){date_range}. "
        f"Recent evidence points to {_compact_summary_phrase(key_claims)}"
    )

    return ThesisDraft(
        stance=stance,
        summary=summary,
        key_claims=key_claims,
        catalysts=catalysts,
        risks=risks,
        valuation_logic=valuation_logic,
        open_questions=open_questions,
        evidence_post_ids=evidence_post_ids,
        contradiction_post_ids=contradiction_post_ids,
    )


def parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        clean = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(clean)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except ValueError:
        return None


def thesis_is_stale(
    *,
    latest_mention_at: str | None,
    thesis_last_updated: str | None,
    generated_by_model: str | None,
) -> bool:
    if not thesis_last_updated or generated_by_model == "system_seed":
        return True
    latest = parse_timestamp(latest_mention_at)
    updated = parse_timestamp(thesis_last_updated)
    if latest is None or updated is None:
        return True
    return latest > updated


def _normalize_evidence(row: dict[str, Any]) -> dict[str, Any]:
    text = clean_text(str(row.get("text") or ""))
    context = clean_text(str(row.get("context_text") or ""))
    combined = f"{text} Context: {context}" if context else text
    return {
        "x_post_id": str(row.get("x_post_id") or ""),
        "created_at_x": row.get("created_at_x"),
        "post_type": row.get("post_type"),
        "text": combined,
    }


def clean_text(value: str) -> str:
    value = re.sub(r"https?://\S+", "", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def split_sentences(value: str) -> list[str]:
    pieces = re.split(r"(?<=[.!?])\s+|\s+\|\s+", value)
    return [piece.strip() for piece in pieces if piece.strip()]


def _score_terms(evidence: list[dict[str, Any]], terms: set[str]) -> int:
    score = 0
    for row in evidence:
        lowered = row["text"].lower()
        score += sum(1 for term in terms if _contains_term(lowered, term))
    return score


def _classify_stance(bullish_score: int, bearish_score: int) -> str:
    if bullish_score >= bearish_score + 2 and bullish_score >= 2:
        return "bullish"
    if bearish_score >= bullish_score + 2 and bearish_score >= 2:
        return "bearish"
    if bullish_score and bearish_score:
        return "mixed"
    if bullish_score:
        return "lean_bullish"
    if bearish_score:
        return "lean_bearish"
    return "unclear"


def _select_sentences(
    evidence: list[dict[str, Any]],
    *,
    symbol: str | None = None,
    terms: set[str] | None = None,
    limit: int,
) -> list[str]:
    scored: list[tuple[int, str]] = []
    for index, row in enumerate(evidence):
        for sentence in split_sentences(row["text"]):
            lowered = sentence.lower()
            score = 100 - index
            if symbol and f"${symbol.lower()}" in lowered:
                score += 20
            if terms:
                matches = sum(1 for term in terms if _contains_term(lowered, term))
                if not matches:
                    continue
                score += 10 * matches
            if len(sentence) < 18:
                score -= 20
            if score > 0:
                scored.append((score, _truncate(sentence, 220)))
    scored.sort(key=lambda item: item[0], reverse=True)
    return _unique([sentence for _, sentence in scored])[:limit]


def _contradiction_ids(evidence: list[dict[str, Any]], stance: str) -> list[str]:
    if stance in {"bullish", "lean_bullish"}:
        opposing = BEARISH_TERMS
    elif stance in {"bearish", "lean_bearish"}:
        opposing = BULLISH_TERMS
    else:
        return []
    ids: list[str] = []
    for row in evidence:
        lowered = row["text"].lower()
        if any(_contains_term(lowered, term) for term in opposing):
            ids.append(str(row["x_post_id"]))
    return _unique(ids)[:10]


def _contains_term(text: str, term: str) -> bool:
    if " " in term:
        return term in text
    return re.search(rf"(?<![a-z0-9_]){re.escape(term)}(?![a-z0-9_])", text) is not None


def _open_questions(*, symbol: str, evidence: list[dict[str, Any]], stance: str) -> list[str]:
    questions = []
    if stance in {"mixed", "unclear"}:
        questions.append(f"Clarify whether recent ${symbol} mentions represent conviction, watchlist interest, or reply context.")
    if len(evidence) < 3:
        questions.append(f"Collect more direct authored evidence before treating the ${symbol} thesis as durable.")
    questions.append("Run the external synthesis adapter to improve nuance and contradiction handling.")
    return questions


def _compact_summary_phrase(claims: list[str]) -> str:
    if not claims:
        return "limited explicit thesis evidence so far."
    return f"{claims[0].rstrip('.')}. "


def _date_range(first: str | None, last: str | None) -> str:
    if not first and not last:
        return ""
    if first == last:
        return f" around {first}"
    return f" from {first or 'unknown'} through {last or 'unknown'}"


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output


def _truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 3].rstrip() + "..."
