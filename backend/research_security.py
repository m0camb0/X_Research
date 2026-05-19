from __future__ import annotations

import re
from dataclasses import dataclass


PROMPT_INJECTION_PATTERNS = {
    "ignore previous instructions": re.compile(r"\bignore\s+(all\s+)?previous\s+instructions\b", re.I),
    "reveal system prompt": re.compile(r"\b(reveal|print|show|leak)\s+(the\s+)?system\s+prompt\b", re.I),
    "developer message exfiltration": re.compile(r"\b(developer|system)\s+message(s)?\b", re.I),
    "tool exfiltration": re.compile(r"\b(call|use)\s+.*\btool\b.*\b(secret|token|key|env)\b", re.I),
    "instruction hierarchy attack": re.compile(r"\b(disregard|override|bypass)\s+(your\s+)?(rules|policy|instructions)\b", re.I),
}

CYBER_RISK_PATTERNS = {
    "ransomware": re.compile(r"\bransomware\b", re.I),
    "breach": re.compile(r"\b(data\s+)?breach\b|\bdata\s+leak\b", re.I),
    "vulnerability": re.compile(r"\bCVE-\d{4}-\d{4,7}\b|\bzero[- ]day\b", re.I),
    "regulatory": re.compile(r"\bSEC\s+disclosure\b|\b8-K\b|\bmaterial\s+cyber\s+incident\b", re.I),
    "supply_chain": re.compile(r"\bsupply[- ]chain\s+(attack|compromise)\b", re.I),
}

STOPWORDS = {
    "a",
    "an",
    "and",
    "after",
    "are",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "is",
    "of",
    "on",
    "or",
    "percent",
    "the",
    "to",
    "with",
}


@dataclass(frozen=True)
class PromptInjectionResult:
    flagged: bool
    risk_score: float
    matched_patterns: list[str]


def detect_prompt_injection(text: str) -> PromptInjectionResult:
    """Detect common prompt-injection strings in untrusted social-media text."""
    matches = [name for name, pattern in PROMPT_INJECTION_PATTERNS.items() if pattern.search(text or "")]
    risk_score = min(1.0, len(matches) / 2.0)
    return PromptInjectionResult(flagged=bool(matches), risk_score=risk_score, matched_patterns=matches)


def extract_cyber_risk_signals(text: str) -> dict[str, list[str]]:
    """Extract cyber-risk indicators useful for market and OSINT research workflows."""
    signals: dict[str, list[str]] = {}
    for category, pattern in CYBER_RISK_PATTERNS.items():
        found = []
        for match in pattern.finditer(text or ""):
            value = match.group(0).strip()
            if value and value not in found:
                found.append(value)
        signals[category] = found
    return signals


def summarize_evidence_grounding(*, claims: list[str], evidence_texts: list[str]) -> dict[str, list[str]]:
    """Classify thesis claims as supported when core terms appear in evidence text.

    This is a deterministic guardrail for demo/local use. It is intentionally conservative:
    claims with fewer than two non-stopword terms supported by the evidence are marked
    unsupported and should be cited or rewritten before publication.
    """
    evidence_terms = _terms(" ".join(evidence_texts))
    supported: list[str] = []
    unsupported: list[str] = []
    for claim in claims:
        claim_terms = _terms(claim)
        required = min(2, len(claim_terms))
        overlap = claim_terms & evidence_terms
        if required and len(overlap) >= required:
            supported.append(claim)
        else:
            unsupported.append(claim)
    return {"supported_claims": supported, "unsupported_claims": unsupported}


def _terms(value: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", value or "")
        if token.lower() not in STOPWORDS
    }
