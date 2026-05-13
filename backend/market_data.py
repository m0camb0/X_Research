from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx


class MarketDataError(RuntimeError):
    pass


@dataclass(frozen=True)
class PricePoint:
    symbol: str
    price: float
    currency: str
    source: str
    precision: str
    observed_at: str
    raw: dict[str, Any]


class MarketDataProvider(Protocol):
    source: str

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        ...

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        ...


def parse_x_timestamp(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def unix_ms_to_iso(value: int | float) -> str:
    return datetime.fromtimestamp(float(value) / 1000, tz=UTC).isoformat()


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise MarketDataError(f"Invalid price value: {value!r}") from error


class TwelveDataProvider:
    source = "twelvedata"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise MarketDataError("TWELVE_DATA_API_KEY is missing.")
        self.api_key = api_key

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        target = parse_x_timestamp(timestamp)
        start = target - timedelta(days=7)
        data = self._get(
            "/time_series",
            {
                "symbol": symbol,
                "interval": "1day",
                "start_date": start.strftime("%Y-%m-%d"),
                "end_date": target.strftime("%Y-%m-%d"),
                "order": "DESC",
                "apikey": self.api_key,
            },
        )
        values = data.get("values") or []
        if not values:
            raise MarketDataError(f"No daily prices returned for {symbol}")

        target_date = target.date()
        best: dict[str, Any] | None = None
        for row in values:
            row_date = datetime.fromisoformat(str(row["datetime"])).date()
            if row_date <= target_date:
                best = row
                break

        if not best:
            raise MarketDataError(f"No price at or before {timestamp} for {symbol}")

        currency = str(data.get("meta", {}).get("currency") or "USD")
        observed_at = f"{best['datetime']}T00:00:00Z"
        return PricePoint(
            symbol=symbol,
            price=_as_float(best.get("close")),
            currency=currency,
            source=self.source,
            precision="daily_close",
            observed_at=observed_at,
            raw={"time_series": data, "selected": best},
        )

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        data = self._get("/price", {"symbol": symbol, "apikey": self.api_key})
        price = data.get("price")
        if price is None:
            return None
        return PricePoint(
            symbol=symbol,
            price=_as_float(price),
            currency="USD",
            source=self.source,
            precision="latest_quote",
            observed_at=datetime.now(UTC).isoformat(),
            raw=data,
        )

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(base_url="https://api.twelvedata.com", timeout=30.0) as client:
                response = client.get(path, params=params)
        except httpx.HTTPError as error:
            raise MarketDataError(f"Twelve Data request failed: {error}") from error
        if response.status_code >= 400:
            raise MarketDataError(f"Twelve Data request failed: {response.status_code} {response.text[:300]}")
        data = response.json()
        if str(data.get("status", "")).lower() == "error":
            raise MarketDataError(str(data.get("message") or data))
        return data


class PolygonProvider:
    source = "polygon"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise MarketDataError("POLYGON_API_KEY is missing.")
        self.api_key = api_key

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        target = parse_x_timestamp(timestamp)
        data = self._daily_bars(symbol, target - timedelta(days=10), target)
        selected = self._select_daily_bar(data, target)
        observed_at = unix_ms_to_iso(selected["t"])
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(selected.get("c")),
            currency="USD",
            source=self.source,
            precision="daily_close",
            observed_at=observed_at,
            raw={"selected": selected, "aggregate": data},
        )

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        now = datetime.now(UTC)
        data = self._daily_bars(symbol, now - timedelta(days=10), now)
        results = data.get("results") or []
        if not results:
            return None
        selected = results[0]
        observed_at = unix_ms_to_iso(selected["t"])
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(selected.get("c")),
            currency="USD",
            source=self.source,
            precision="latest_daily_close",
            observed_at=observed_at,
            raw={"selected": selected, "aggregate": data},
        )

    def _daily_bars(self, symbol: str, start: datetime, end: datetime) -> dict[str, Any]:
        return self._get(
            f"/v2/aggs/ticker/{symbol.upper()}/range/1/day/{start.date().isoformat()}/{end.date().isoformat()}",
            {
                "adjusted": "true",
                "sort": "desc",
                "limit": 10,
                "apiKey": self.api_key,
            },
        )

    def _select_daily_bar(self, data: dict[str, Any], target: datetime) -> dict[str, Any]:
        target_date = target.date()
        for row in data.get("results") or []:
            row_date = datetime.fromtimestamp(float(row["t"]) / 1000, tz=UTC).date()
            if row_date <= target_date:
                return row
        raise MarketDataError("No Polygon daily bar at or before target timestamp.")

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(base_url="https://api.polygon.io", timeout=30.0) as client:
                response = client.get(path, params=params)
        except httpx.HTTPError as error:
            raise MarketDataError(f"Polygon request failed: {error}") from error
        if response.status_code >= 400:
            raise MarketDataError(f"Polygon request failed: {response.status_code} {response.text[:300]}")
        data = response.json()
        if str(data.get("status", "")).lower() in {"error", "not_authorized"}:
            raise MarketDataError(str(data.get("error") or data.get("message") or data))
        return data


class AlpacaIexProvider:
    source = "alpaca_iex"

    def __init__(self, api_key: str, api_secret: str) -> None:
        if not api_key or not api_secret:
            raise MarketDataError("ALPACA_API_KEY and ALPACA_API_SECRET are required.")
        self.api_key = api_key
        self.api_secret = api_secret

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        target = parse_x_timestamp(timestamp)
        data = self._get(
            f"/v2/stocks/{symbol.upper()}/bars",
            {
                "feed": "iex",
                "timeframe": "1Day",
                "start": (target - timedelta(days=10)).date().isoformat(),
                "end": target.date().isoformat(),
                "limit": 10,
                "sort": "desc",
            },
        )
        bars = data.get("bars") or []
        if not bars:
            raise MarketDataError(f"No Alpaca IEX bars returned for {symbol}")
        selected = bars[0]
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(selected.get("c")),
            currency="USD",
            source=self.source,
            precision="iex_daily_close",
            observed_at=str(selected.get("t") or datetime.now(UTC).isoformat()),
            raw={"selected": selected, "bars": data},
        )

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        data = self._get(f"/v2/stocks/{symbol.upper()}/trades/latest", {"feed": "iex"})
        trade = data.get("trade") or {}
        price = trade.get("p")
        if price is None:
            return None
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(price),
            currency="USD",
            source=self.source,
            precision="iex_only",
            observed_at=str(trade.get("t") or datetime.now(UTC).isoformat()),
            raw=data,
        )

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "APCA-API-KEY-ID": self.api_key,
            "APCA-API-SECRET-KEY": self.api_secret,
        }
        try:
            with httpx.Client(base_url="https://data.alpaca.markets", timeout=30.0) as client:
                response = client.get(path, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise MarketDataError(f"Alpaca request failed: {error}") from error
        if response.status_code >= 400:
            raise MarketDataError(f"Alpaca request failed: {response.status_code} {response.text[:300]}")
        return response.json()


class MarketstackProvider:
    source = "marketstack"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise MarketDataError("MARKETSTACK_API_KEY is missing.")
        self.api_key = api_key

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        target = parse_x_timestamp(timestamp)
        data = self._get(
            "/v1/eod",
            {
                "access_key": self.api_key,
                "symbols": symbol.upper(),
                "date_from": (target - timedelta(days=10)).date().isoformat(),
                "date_to": target.date().isoformat(),
                "sort": "DESC",
                "limit": 10,
            },
        )
        row = self._select_eod(data)
        return PricePoint(
            symbol=str(row.get("symbol") or symbol).upper(),
            price=_as_float(row.get("close")),
            currency=str(row.get("currency") or "USD"),
            source=self.source,
            precision="daily_close",
            observed_at=str(row.get("date") or target.isoformat()),
            raw={"selected": row, "eod": data},
        )

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        data = self._get(
            "/v1/eod/latest",
            {
                "access_key": self.api_key,
                "symbols": symbol.upper(),
                "limit": 1,
            },
        )
        row = self._select_eod(data)
        return PricePoint(
            symbol=str(row.get("symbol") or symbol).upper(),
            price=_as_float(row.get("close")),
            currency=str(row.get("currency") or "USD"),
            source=self.source,
            precision="latest_daily_close",
            observed_at=str(row.get("date") or datetime.now(UTC).isoformat()),
            raw={"selected": row, "eod": data},
        )

    def _select_eod(self, data: dict[str, Any]) -> dict[str, Any]:
        rows = data.get("data") or []
        if not rows:
            error = data.get("error") or {}
            raise MarketDataError(str(error.get("message") or "No Marketstack EOD data returned."))
        return rows[0]

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(base_url="https://api.marketstack.com", timeout=30.0) as client:
                response = client.get(path, params=params)
        except httpx.HTTPError as error:
            raise MarketDataError(f"Marketstack request failed: {error}") from error
        if response.status_code >= 400:
            raise MarketDataError(f"Marketstack request failed: {response.status_code} {response.text[:300]}")
        data = response.json()
        if data.get("error"):
            raise MarketDataError(str(data["error"].get("message") or data["error"]))
        return data


class AlphaVantageProvider:
    source = "alphavantage"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise MarketDataError("ALPHA_VANTAGE_API_KEY is missing.")
        self.api_key = api_key

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        target = parse_x_timestamp(timestamp)
        data = self._get(
            {
                "function": "TIME_SERIES_DAILY",
                "symbol": symbol.upper(),
                "outputsize": "compact",
                "apikey": self.api_key,
            }
        )
        series = data.get("Time Series (Daily)") or {}
        if not series:
            raise MarketDataError(f"No Alpha Vantage daily prices returned for {symbol}")

        selected_date = None
        selected_row = None
        for date_key in sorted(series.keys(), reverse=True):
            row_date = datetime.fromisoformat(date_key).date()
            if row_date <= target.date():
                selected_date = date_key
                selected_row = series[date_key]
                break
        if selected_row is None or selected_date is None:
            raise MarketDataError(f"No Alpha Vantage daily price at or before {timestamp} for {symbol}")

        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(selected_row.get("4. close")),
            currency="USD",
            source=self.source,
            precision="daily_close",
            observed_at=f"{selected_date}T00:00:00Z",
            raw={"selected_date": selected_date, "selected": selected_row, "daily": data},
        )

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        data = self._get(
            {
                "function": "GLOBAL_QUOTE",
                "symbol": symbol.upper(),
                "apikey": self.api_key,
            }
        )
        quote = data.get("Global Quote") or {}
        price = quote.get("05. price")
        if price is None:
            return None
        observed_date = quote.get("07. latest trading day")
        observed_at = f"{observed_date}T00:00:00Z" if observed_date else datetime.now(UTC).isoformat()
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(price),
            currency="USD",
            source=self.source,
            precision="latest_daily_quote",
            observed_at=observed_at,
            raw=data,
        )

    def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(base_url="https://www.alphavantage.co", timeout=30.0) as client:
                response = client.get("/query", params=params)
        except httpx.HTTPError as error:
            raise MarketDataError(f"Alpha Vantage request failed: {error}") from error
        if response.status_code >= 400:
            raise MarketDataError(f"Alpha Vantage request failed: {response.status_code} {response.text[:300]}")
        data = response.json()
        for key in ("Error Message", "Note", "Information"):
            if data.get(key):
                raise MarketDataError(str(data[key]))
        return data


class EodhdProvider:
    source = "eodhd"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise MarketDataError("EODHD_API_KEY is missing.")
        self.api_key = api_key

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        target = parse_x_timestamp(timestamp)
        data = self._get_eod(symbol, target - timedelta(days=10), target)
        selected = self._select_eod_row(data, target)
        observed_at = f"{selected['date']}T00:00:00Z"
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(selected.get("adjusted_close") or selected.get("close")),
            currency=str(selected.get("currency") or "USD"),
            source=self.source,
            precision="daily_close",
            observed_at=observed_at,
            raw={"selected": selected, "eod": data},
        )

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        now = datetime.now(UTC)
        data = self._get_eod(symbol, now - timedelta(days=10), now)
        rows = [row for row in data if isinstance(row, dict)]
        if not rows:
            return None
        rows.sort(key=lambda row: str(row.get("date") or ""), reverse=True)
        selected = rows[0]
        observed_at = f"{selected['date']}T00:00:00Z" if selected.get("date") else now.isoformat()
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(selected.get("adjusted_close") or selected.get("close")),
            currency=str(selected.get("currency") or "USD"),
            source=self.source,
            precision="latest_daily_close",
            observed_at=observed_at,
            raw={"selected": selected, "eod": data},
        )

    def _get_eod(self, symbol: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        data = self._get(
            f"/api/eod/{to_eodhd_symbol(symbol)}",
            {
                "api_token": self.api_key,
                "fmt": "json",
                "from": start.date().isoformat(),
                "to": end.date().isoformat(),
            },
        )
        if isinstance(data, dict) and data.get("error"):
            raise MarketDataError(str(data["error"]))
        if isinstance(data, dict) and data.get("message"):
            raise MarketDataError(str(data["message"]))
        if not isinstance(data, list):
            raise MarketDataError(f"Unexpected EODHD EOD response for {symbol}: {data!r}")
        if not data:
            raise MarketDataError(f"No EODHD daily prices returned for {symbol}")
        return data

    def _select_eod_row(self, data: list[dict[str, Any]], target: datetime) -> dict[str, Any]:
        target_date = target.date()
        rows = sorted(
            (row for row in data if isinstance(row, dict) and row.get("date")),
            key=lambda row: str(row["date"]),
            reverse=True,
        )
        for row in rows:
            row_date = datetime.fromisoformat(str(row["date"])).date()
            if row_date <= target_date:
                return row
        raise MarketDataError("No EODHD daily bar at or before target timestamp.")

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        try:
            with httpx.Client(base_url="https://eodhd.com", timeout=30.0) as client:
                response = client.get(path, params=params)
        except httpx.HTTPError as error:
            raise MarketDataError(f"EODHD request failed: {error}") from error
        if response.status_code >= 400:
            raise MarketDataError(f"EODHD request failed: {response.status_code} {response.text[:300]}")
        return response.json()


CRYPTO_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "BNB": "binancecoin",
    "XRP": "ripple",
    "DOGE": "dogecoin",
    "ADA": "cardano",
    "AVAX": "avalanche-2",
    "LINK": "chainlink",
    "LTC": "litecoin",
}


class CoinGeckoProvider:
    source = "coingecko"

    def supports(self, symbol: str) -> bool:
        return symbol.upper() in CRYPTO_IDS

    def get_price_at(self, symbol: str, timestamp: str) -> PricePoint:
        coin_id = CRYPTO_IDS.get(symbol.upper())
        if not coin_id:
            raise MarketDataError(f"CoinGecko mapping missing for {symbol}")

        target = parse_x_timestamp(timestamp)
        start = int((target - timedelta(hours=2)).timestamp())
        end = int((target + timedelta(hours=2)).timestamp())
        data = self._get(f"/api/v3/coins/{coin_id}/market_chart/range", {"vs_currency": "usd", "from": start, "to": end})
        prices = data.get("prices") or []
        if not prices:
            raise MarketDataError(f"No CoinGecko prices returned for {symbol}")

        target_ms = int(target.timestamp() * 1000)
        before_or_at = [point for point in prices if int(point[0]) <= target_ms]
        selected = before_or_at[-1] if before_or_at else prices[0]
        observed_at = datetime.fromtimestamp(int(selected[0]) / 1000, tz=UTC).isoformat()
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(selected[1]),
            currency="USD",
            source=self.source,
            precision="coingecko_range",
            observed_at=observed_at,
            raw={"selected": selected, "range": data},
        )

    def get_latest_price(self, symbol: str) -> PricePoint | None:
        coin_id = CRYPTO_IDS.get(symbol.upper())
        if not coin_id:
            return None
        data = self._get("/api/v3/simple/price", {"ids": coin_id, "vs_currencies": "usd"})
        price = data.get(coin_id, {}).get("usd")
        if price is None:
            return None
        return PricePoint(
            symbol=symbol.upper(),
            price=_as_float(price),
            currency="USD",
            source=self.source,
            precision="latest_quote",
            observed_at=datetime.now(UTC).isoformat(),
            raw=data,
        )

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(base_url="https://api.coingecko.com", timeout=30.0) as client:
                response = client.get(path, params=params)
        except httpx.HTTPError as error:
            raise MarketDataError(f"CoinGecko request failed: {error}") from error
        if response.status_code >= 400:
            raise MarketDataError(f"CoinGecko request failed: {response.status_code} {response.text[:300]}")
        return response.json()


@dataclass(frozen=True)
class MarketDataProviderConfig:
    polygon_api_key: str = ""
    alpaca_api_key: str = ""
    alpaca_api_secret: str = ""
    marketstack_api_key: str = ""
    alpha_vantage_api_key: str = ""
    eodhd_api_key: str = ""
    twelve_data_api_key: str = ""


class MarketDataRouter:
    def __init__(self, config: MarketDataProviderConfig) -> None:
        self.config = config
        self.coingecko = CoinGeckoProvider()
        self.polygon = PolygonProvider(config.polygon_api_key) if config.polygon_api_key else None
        self.alpaca = (
            AlpacaIexProvider(config.alpaca_api_key, config.alpaca_api_secret)
            if config.alpaca_api_key and config.alpaca_api_secret
            else None
        )
        self.marketstack = MarketstackProvider(config.marketstack_api_key) if config.marketstack_api_key else None
        self.alphavantage = AlphaVantageProvider(config.alpha_vantage_api_key) if config.alpha_vantage_api_key else None
        self.eodhd = EodhdProvider(config.eodhd_api_key) if config.eodhd_api_key else None
        self.twelvedata = TwelveDataProvider(config.twelve_data_api_key) if config.twelve_data_api_key else None

    def get_reference_price(self, asset: dict[str, Any], timestamp: str) -> PricePoint:
        return self._run_first_available(
            self._reference_candidates(asset),
            asset_symbol(asset),
            timestamp,
            mode="reference",
        )

    def get_latest_price(self, asset: dict[str, Any]) -> PricePoint | None:
        symbol = asset_symbol(asset)
        errors: list[str] = []
        for provider in self._latest_candidates(asset):
            try:
                latest = provider.get_latest_price(symbol)
                if latest:
                    return latest
            except MarketDataError as error:
                errors.append(f"{provider.source}: {error}")
        if errors:
            raise MarketDataError("; ".join(errors))
        return None

    def _run_first_available(
        self,
        providers: list[MarketDataProvider],
        symbol: str,
        timestamp: str,
        *,
        mode: str,
    ) -> PricePoint:
        errors: list[str] = []
        for provider in providers:
            try:
                return provider.get_price_at(symbol, timestamp)
            except MarketDataError as error:
                errors.append(f"{provider.source}: {error}")
        if errors:
            raise MarketDataError("; ".join(errors))
        raise MarketDataError(
            f"No configured {mode} market-data provider for {symbol}. "
            "Add POLYGON_API_KEY for US/OTC, MARKETSTACK_API_KEY for international EOD, "
            "EODHD_API_KEY, ALPHA_VANTAGE_API_KEY or TWELVE_DATA_API_KEY as a fallback, "
            "or use crypto symbols covered by CoinGecko."
        )

    def _reference_candidates(self, asset: dict[str, Any]) -> list[MarketDataProvider]:
        symbol = asset_symbol(asset)
        asset_type = str(asset.get("asset_type") or "").lower()
        exchange = str(asset.get("exchange") or "").upper()
        candidates: list[MarketDataProvider] = []

        if self.coingecko.supports(symbol) or asset_type == "crypto":
            candidates.append(self.coingecko)
        if asset_type in {"us_stock", "otc"} or exchange in {"US", "UN", "UW", "UA"}:
            if self.polygon:
                candidates.append(self.polygon)
            if self.alphavantage:
                candidates.append(self.alphavantage)
            if self.twelvedata:
                candidates.append(self.twelvedata)
        elif asset_type == "global_equity":
            if self.eodhd:
                candidates.append(self.eodhd)
            if self.marketstack:
                candidates.append(self.marketstack)
            if self.alphavantage:
                candidates.append(self.alphavantage)
            if self.twelvedata:
                candidates.append(self.twelvedata)
        else:
            if self.polygon:
                candidates.append(self.polygon)
            if self.marketstack:
                candidates.append(self.marketstack)
            if self.eodhd:
                candidates.append(self.eodhd)
            if self.alphavantage:
                candidates.append(self.alphavantage)
            if self.twelvedata:
                candidates.append(self.twelvedata)

        return dedupe_providers(candidates)

    def _latest_candidates(self, asset: dict[str, Any]) -> list[MarketDataProvider]:
        symbol = asset_symbol(asset)
        asset_type = str(asset.get("asset_type") or "").lower()
        exchange = str(asset.get("exchange") or "").upper()
        candidates: list[MarketDataProvider] = []

        if self.coingecko.supports(symbol) or asset_type == "crypto":
            candidates.append(self.coingecko)
        if asset_type in {"us_stock", "otc"} or exchange in {"US", "UN", "UW", "UA"}:
            if self.alpaca:
                candidates.append(self.alpaca)
            if self.polygon:
                candidates.append(self.polygon)
            if self.alphavantage:
                candidates.append(self.alphavantage)
            if self.twelvedata:
                candidates.append(self.twelvedata)
        elif asset_type == "global_equity":
            if self.eodhd:
                candidates.append(self.eodhd)
            if self.marketstack:
                candidates.append(self.marketstack)
            if self.alphavantage:
                candidates.append(self.alphavantage)
            if self.twelvedata:
                candidates.append(self.twelvedata)
        else:
            if self.alpaca:
                candidates.append(self.alpaca)
            if self.polygon:
                candidates.append(self.polygon)
            if self.marketstack:
                candidates.append(self.marketstack)
            if self.eodhd:
                candidates.append(self.eodhd)
            if self.alphavantage:
                candidates.append(self.alphavantage)
            if self.twelvedata:
                candidates.append(self.twelvedata)

        return dedupe_providers(candidates)


def asset_symbol(asset: dict[str, Any]) -> str:
    return str(asset.get("provider_symbol") or asset.get("symbol") or "").lstrip("$").upper()


def to_eodhd_symbol(symbol: str) -> str:
    clean = symbol.strip().lstrip("$").upper()
    if "." in clean or "-" in clean:
        return clean
    return f"{clean}.US"


def dedupe_providers(providers: list[MarketDataProvider]) -> list[MarketDataProvider]:
    seen: set[str] = set()
    deduped: list[MarketDataProvider] = []
    for provider in providers:
        if provider.source in seen:
            continue
        seen.add(provider.source)
        deduped.append(provider)
    return deduped
