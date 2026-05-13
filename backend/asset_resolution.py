from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import httpx

from backend.market_data import CRYPTO_IDS


class AssetResolutionError(RuntimeError):
    pass


CRYPTO_NAMES = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "BNB": "BNB",
    "XRP": "XRP",
    "DOGE": "Dogecoin",
    "ADA": "Cardano",
    "AVAX": "Avalanche",
    "LINK": "Chainlink",
    "LTC": "Litecoin",
}


@dataclass(frozen=True)
class AssetCandidate:
    provider: str
    provider_symbol: str
    asset_type: str
    exchange: str
    currency: str
    figi: str
    composite_figi: str
    share_class_figi: str
    instrument_name: str
    mic_code: str
    country: str
    confidence: float
    raw: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AssetResolutionResult:
    status: str
    source: str
    primary: AssetCandidate | None
    candidates: list[AssetCandidate]
    raw: dict[str, Any]
    message: str = ""


class OpenFigiResolver:
    source = "openfigi"

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key

    def resolve(self, symbol: str) -> AssetResolutionResult:
        clean_symbol = normalize_symbol(symbol)
        crypto = resolve_crypto(clean_symbol)
        if crypto:
            return AssetResolutionResult(
                status="resolved",
                source=crypto.provider,
                primary=crypto,
                candidates=[crypto],
                raw={"resolver": "crypto_static_map", "symbol": clean_symbol},
            )

        response = self._mapping_request(clean_symbol)
        raw_candidates = (response[0].get("data") if response else None) or []
        if not raw_candidates:
            message = str((response[0] if response else {}).get("warning") or "No OpenFIGI match found.")
            return AssetResolutionResult(
                status="unresolved",
                source=self.source,
                primary=None,
                candidates=[],
                raw={"request_symbol": clean_symbol, "response": response},
                message=message,
            )

        candidates = [
            candidate
            for candidate in (self._candidate_from_openfigi(clean_symbol, item) for item in raw_candidates)
            if candidate.asset_type != "excluded"
        ]
        candidates.sort(key=lambda item: item.confidence, reverse=True)
        candidates = candidates[:10]

        if not candidates:
            return AssetResolutionResult(
                status="unresolved",
                source=self.source,
                primary=None,
                candidates=[],
                raw={"request_symbol": clean_symbol, "response": response},
                message="OpenFIGI returned matches, but none looked like tradable equities.",
            )

        primary = candidates[0]
        runner_up = candidates[1] if len(candidates) > 1 else None
        if primary.confidence >= 0.78 and (runner_up is None or primary.confidence - runner_up.confidence >= 0.12):
            status = "resolved"
        else:
            status = "ambiguous"

        return AssetResolutionResult(
            status=status,
            source=self.source,
            primary=primary if status == "resolved" else None,
            candidates=candidates,
            raw={"request_symbol": clean_symbol, "response": response},
            message="" if status == "resolved" else "Multiple plausible OpenFIGI matches need review.",
        )

    def _mapping_request(self, symbol: str) -> list[dict[str, Any]]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-OPENFIGI-APIKEY"] = self.api_key
        payload = [
            {
                "idType": "TICKER",
                "idValue": symbol,
                "marketSecDes": "Equity",
                "includeUnlistedEquities": True,
            }
        ]
        with httpx.Client(base_url="https://api.openfigi.com", timeout=30.0) as client:
            try:
                response = client.post("/v3/mapping", headers=headers, json=payload)
            except httpx.HTTPError as error:
                raise AssetResolutionError(f"OpenFIGI request failed: {error}") from error
        if response.status_code >= 400:
            raise AssetResolutionError(f"OpenFIGI request failed: {response.status_code} {response.text[:300]}")
        data = response.json()
        if not isinstance(data, list):
            raise AssetResolutionError(f"Unexpected OpenFIGI response: {data!r}")
        return data

    def _candidate_from_openfigi(self, requested_symbol: str, item: dict[str, Any]) -> AssetCandidate:
        ticker = str(item.get("ticker") or "").upper()
        exchange = str(item.get("exchCode") or "")
        security_type = str(item.get("securityType") or "")
        security_type_2 = str(item.get("securityType2") or "")
        market_sector = str(item.get("marketSector") or "")
        name = str(item.get("name") or item.get("securityDescription") or "")

        if _looks_like_derivative(security_type, security_type_2, ticker):
            asset_type = "excluded"
        elif exchange.upper() in {"US", "UN", "UW", "UA"}:
            asset_type = "us_stock"
        elif "otc" in exchange.lower():
            asset_type = "otc"
        elif market_sector.lower() == "equity":
            asset_type = "global_equity"
        else:
            asset_type = "unknown"

        confidence = 0.15
        if ticker == requested_symbol:
            confidence += 0.35
        if market_sector.lower() == "equity":
            confidence += 0.15
        if "common" in security_type_2.lower() or "common" in security_type.lower():
            confidence += 0.15
        if exchange.upper() == "US":
            confidence += 0.12
        if name:
            confidence += 0.05
        if asset_type == "global_equity":
            confidence -= 0.05
        confidence = max(0.0, min(confidence, 0.98))

        return AssetCandidate(
            provider=self.source,
            provider_symbol=ticker or requested_symbol,
            asset_type=asset_type,
            exchange=exchange,
            currency="USD" if exchange.upper() in {"US", "UN", "UW", "UA"} else "",
            figi=str(item.get("figi") or ""),
            composite_figi=str(item.get("compositeFIGI") or ""),
            share_class_figi=str(item.get("shareClassFIGI") or ""),
            instrument_name=name,
            mic_code=str(item.get("micCode") or ""),
            country="US" if exchange.upper() in {"US", "UN", "UW", "UA"} else "",
            confidence=confidence,
            raw=item,
        )


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().lstrip("$").upper()


def resolve_crypto(symbol: str) -> AssetCandidate | None:
    clean_symbol = normalize_symbol(symbol)
    if clean_symbol not in CRYPTO_IDS:
        return None
    return AssetCandidate(
        provider="coingecko",
        provider_symbol=clean_symbol,
        asset_type="crypto",
        exchange="crypto",
        currency="USD",
        figi="",
        composite_figi="",
        share_class_figi="",
        instrument_name=CRYPTO_NAMES.get(clean_symbol, clean_symbol),
        mic_code="",
        country="",
        confidence=0.95,
        raw={"coin_id": CRYPTO_IDS[clean_symbol]},
    )


def _looks_like_derivative(security_type: str, security_type_2: str, ticker: str) -> bool:
    combined = f"{security_type} {security_type_2}".lower()
    if any(word in combined for word in ["option", "warrant", "right", "future"]):
        return True
    return " " in ticker
