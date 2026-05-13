# Market Data Provider Research

Last updated: 2026-05-03

## Bottom Line

There does not appear to be one free provider that cleanly covers all of:

- US stocks
- OTC
- Global/international equities
- Current/latest prices
- Historical price at tweet timestamp
- Intraday bars
- Crypto

The best free architecture is a provider stack with explicit precision labels:

1. **US stocks/OTC reference prices:** Polygon free tier first.
2. **US current/latest prices:** Alpaca free IEX feed or Polygon latest available data.
3. **International daily reference prices:** Marketstack free tier, Alpha Vantage, Stooq/yfinance fallback, or paid low-cost provider later.
4. **Crypto:** CoinGecko for historical/current prices; Coinbase WebSocket for major exchange live feed.
5. **Symbol resolution:** OpenFIGI plus provider-specific symbol search.

Every stored price should show:

- provider
- precision: `realtime`, `delayed`, `iex_only`, `daily_close`, `intraday_bar`, `unknown`
- source timestamp
- exchange/currency where available

## Recommended Provider Stack For This App

### 1. Polygon.io

Use for:

- US stocks
- US OTC where covered
- first-mention reference prices
- historical minute/daily aggregates
- corporate actions/reference data

Free tier:

- US stocks
- 5 API calls/minute
- 2 years historical data
- end-of-day data
- reference data
- technical indicators
- minute aggregates

Notes:

- Strongest free fit for US/OTC reference-price work.
- Not the international/global source.
- Rate limit is tight, so cache aggressively.

Source: https://polygon.io/pricing

### 2. Alpaca Market Data

Use for:

- US current/latest prices
- live dashboard updates for US symbols
- IEX-only real-time feed on the free plan

Free tier:

- US stocks and ETFs
- IEX real-time market coverage
- 30 WebSocket symbols
- historical data since 2016
- 200 historical API calls/minute

Notes:

- Excellent for current US price display.
- IEX-only does not represent full-market SIP coverage, so label it clearly as `iex_only`.
- Not useful for global equities.

Source: https://docs.alpaca.markets/docs/about-market-data-api

### 3. Twelve Data

Use for:

- Broad provider abstraction
- symbol search
- US/forex/crypto on free plan
- potential paid upgrade for global EOD and more markets

Free/basic tier:

- 800 API credits/day
- 8 API credits/minute
- real-time US equities/ETFs
- real-time forex
- real-time crypto
- reference data
- technical indicators
- global trial symbols

Notes:

- Good API shape and broad product surface.
- Free tier is not enough for true broad global coverage. Paid tiers unlock more markets/global EOD.
- We already scaffolded Twelve Data in the code, but should not treat it as the only provider.

Sources: https://twelvedata.com/pricing, https://twelvedata.com/docs/advanced/api-usage

### 4. Alpha Vantage

Use for:

- fallback daily/weekly/monthly global equity data
- small-volume testing
- technical indicators
- forex/crypto/macroeconomic data

Free tier:

- Most endpoints accessible
- Standard API usage limit: 25 requests/day
- Global equity time series endpoints
- Quote endpoint exists, but default quote behavior is end-of-day unless entitled/delayed/realtime access is configured

Notes:

- Too restrictive for our main polling/reference-price pipeline.
- Good fallback for occasional unresolved symbols.

Sources: https://www.alphavantage.co/documentation/, https://www.alphavantage.co/premium/

### 5. Marketstack

Use for:

- international end-of-day reference prices
- broad global EOD fallback

Free tier:

- 100 monthly requests
- free end-of-day stock data
- 30,000+ tickers around the world
- real-time/intraday require paid plans

Notes:

- Tiny request budget, but useful for low-volume international reference prices.
- Not enough for frequent current price refreshes.

Source: https://marketstack.com/

### 6. Financial Modeling Prep

Use for:

- fundamentals/reference data
- quote endpoints
- historical prices
- company profiles

Free/basic tier:

- 250 calls/day
- end-of-day historical data
- profile and reference data
- 150+ endpoints

Notes:

- Better as a fundamentals/reference supplement than as the primary price source.
- Pricing tiers imply richer historical/global coverage on paid plans.

Sources: https://site.financialmodelingprep.com/developer/docs/pricing/, https://site.financialmodelingprep.com/developer/docs

### 7. EODHD

Use for:

- possible later low-cost upgrade
- global EOD coverage
- fundamentals
- OTC/international support

Free tier:

- 20 API calls/day
- end-of-day historical data
- limited fundamentals for US exchanges

Notes:

- Free tier is too small and US-limited for our target.
- Paid plans are relatively inexpensive if we outgrow free options.

Source: https://eodhd.com/

### 8. FinancialData.net

Use for:

- symbol lists
- possible paid international daily price coverage

Free tier:

- 300 requests/day
- symbol lists
- market and miscellaneous data

Notes:

- Documentation marks international stock symbols as free, but international stock prices as Standard subscription.
- Useful for symbol resolution; not a free international price solution.

Sources: https://financialdata.net/pricing, https://financialdata.net/documentation

### 9. Stooq

Use for:

- free historical daily data fallback
- experimentation and personal research

Free access:

- accessible through CSV downloads and pandas-datareader
- historical daily prices
- international coverage exists, but ticker naming is idiosyncratic

Notes:

- No official supported API.
- Good fallback/cache source, not a production-grade provider.

Source: https://pydata.github.io/pandas-datareader/devel/readers/stooq.html

### 10. yfinance / Yahoo Finance

Use for:

- development fallback only
- manual validation
- broad global prototyping

Notes:

- yfinance is not affiliated with Yahoo.
- Its docs say it uses publicly available Yahoo APIs and is intended for research/educational purposes.
- Do not make it the production source for the dashboard.

Source: https://ranaroussi.github.io/yfinance/index.html

### 11. CoinGecko

Use for:

- crypto current prices
- crypto historical reference prices
- major coins and long-tail tokens

Notes:

- Supports live and historical crypto prices.
- Historical range granularity depends on time window.
- Good fit for our crypto needs.

Sources: https://www.coingecko.com/en/api, https://docs.coingecko.com/docs/2-get-historical-data

### 12. Coinbase Exchange WebSocket

Use for:

- live exchange-traded crypto pairs
- major crypto current-price stream

Notes:

- Public WebSocket market-data feed is available without authentication.
- Best for major Coinbase-listed pairs, not long-tail tokens.

Source: https://docs.cdp.coinbase.com/exchange/websocket-feed

### 13. OpenFIGI

Use for:

- resolving ambiguous symbols
- mapping tickers to FIGI/exchange metadata
- improving international symbol lookup

Free tier:

- free API
- unauthenticated and authenticated rate limits
- mapping jobs and search/filter endpoints

Notes:

- Not a price source.
- Very useful for separating ambiguous tickers across countries/exchanges.

Source: https://www.openfigi.com/api/documentation

## Implementation Recommendation

Add providers in this order:

1. **OpenFIGI symbol resolver** so `$SIVE`, `$SIVEF`, OTC, ADRs, and international listings can be mapped deliberately.
2. **Polygon provider** for US/OTC historical/current baseline.
3. **Alpaca provider** for IEX-only current price refreshes.
4. **CoinGecko provider** for crypto.
5. **Marketstack or Alpha Vantage provider** for international EOD fallback.
6. Keep **Twelve Data** as the upgrade path for broader global data if its free tier is too narrow.

## Dashboard Changes Needed

The dashboard should not show price as a single generic number. It should show:

- reference price
- current/latest price
- return since reference
- source
- precision badge
- exchange/currency
- unresolved/ambiguous status

Examples:

- `Ref 2.42 USD | daily_close | Polygon | NASDAQ`
- `Now 2.58 USD | iex_only | Alpaca`
- `Ref 1,248 JPY | daily_close | Marketstack | Tokyo`
- `Unresolved: SIVE matches multiple listings`

## Claude Architect Study Notes

This is a provider-abstraction problem.

Bad architecture:

- Dashboard calls one API directly and assumes every ticker is US-listed.

Better architecture:

- Asset resolver maps a mention to a canonical asset.
- Provider router chooses a data provider based on asset type/exchange.
- Market-data adapter normalizes every provider response into one internal `PricePoint`.
- Database stores source, timestamp, precision, and raw provider response.
- Dashboard displays uncertainty instead of hiding it.

The important production principle: external APIs are volatile. Keep them behind stable internal contracts.
