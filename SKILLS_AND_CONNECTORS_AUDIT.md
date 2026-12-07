# Exhaustive Audit: Skills, Hugging Face, Unusual Whales & Platform Connectors
*Date: 2026-12-04 | Workspace: `C:\dev\options-copilot` | Device: `System42`*

---

## 1. Skills Library Audit & Sync Status (53/53 Synced)

### Before Audit
- `C:\dev\options-copilot\skills` contained **37** core quantitative skills copied from `manus_trading_suite\skills`.
- **16** high-value trading, financial-data, macro, ML, and analysis skills existed in `C:\Users\Benna\.manus\skills` but were **not yet copied** into `C:\dev\options-copilot\skills`.
- `C:\Users\Benna\.agents\skills` was audited completely: it holds software/research skills (`sr-screener` is academic PRISMA literature screening, not a stock support/resistance screener — intentionally excluded to avoid clutter).

### Newly Synced into `C:\dev\options-copilot\skills` (+16 Skills -> 53 Total)
1. `options-and-systematic-trading-suite` — Master institutional options suite (0-hallucination quotes, Factor-Deduction Health Score, Robinhood limit walking, 1–2% risk governance).
2. `day-trading-investor-pro` — Price action, VWAP/S&R/RSI divergence, strict stop-loss & psychological discipline.
3. `financial-analysis` — Structured multi-asset APIs: Yahoo Finance (live quotes + non-US), Massive (~60 endpoints: fundamentals, OHLCV, options, SEC 10-K/8-K, macro CPI/yields), Quartr (earnings call transcripts + IR slide decks).
4. `finance-pro-playbooks` — Institutional investment, DCF/comps/LBO, options, ETF, and portfolio playbooks.
5. `stock-analysis` — Company profiles, insider holdings, SEC filings, technicals.
6. `usfiscaldata` — Free US Treasury Fiscal Data REST API (yields, auctions, Treasury statements, debt; no API key required).
7. `data-api` — X/Twitter, Reddit, YouTube, SEC filings, Google Trends, World Bank, financial market APIs.
8. `data-analysis` — Statistical data processing & charting.
9. `birdeye-api` — Solana/crypto market data, OHLCV, token security & whale activity.
10. `huggingface-datasets` — Dataset Viewer API, parquet shards, private HF dataset/trace uploads.
11. `stable-baselines3` — Reinforcement Learning (`PPO`/`SAC`/`TD3`) for optimal execution (`rl-execution`) & dynamic stop-loss policies.
12. `umap-learn` — High-dimensional market regime & correlation clustering.
13. `vaex` — Out-of-core tick/options-chain dataframe processing (millions of rows on local RAM).
14. `excel-generator`, `cash-flow-snapshot`, `variance-analysis` — Financial reporting, spreadsheet exports, and P&L attribution.

*(Already present — 37 skills: `backtrader`, `cointegration-analysis`, `correlation-analysis`, `cost-basis-engine`, `custom-indicators`, `exit-strategies`, `feature-engineering`, `fixed-income`, `kelly-criterion`, `liquidity-analysis`, `market-microstructure`, `market-microstructure-traditional`, `mean-reversion`, `ohlcv-processing`, `options-pricing`, `pandas-ta`, `portfolio-analytics`, `position-sizing`, `regime-detection`, `regulatory-reporting`, `risk-management`, `rl-execution`, `sentiment-analysis`, `signal-classification`, `slippage-modeling`, `strategy-framework`, `ta-lib`, `tax-liability-tracking`, `tax-loss-harvesting`, `trade-accounting`, `trade-journal`, `trading-visualization`, `vectorbt`, `volatility-modeling`, `walk-forward-validation`, `wash-sale-detection`, `yield-analysis`.)*

---

## 2. What You Can Do With Hugging Face MCP (`enabled`, logged in as `@Asentxia`)

Authenticated scopes confirmed: `read-mcp`, `read-repos`, `contribute-repos`, `write-repos`, **`jobs` (Remote Cloud GPU/CPU Compute!)**.

### High-Impact Trading Upgrades Using Hugging Face + Your Local PC
1. **Candlestick Foundation Model — `NeoQuasar/Kronos-base`** (MIT, 102M params, trained on **12B financial K-line candles across 45 exchanges**):
   - Zero-shot forecasts next OHLCV candles & realized volatility directly from Moomoo 5m/15m bars.
   - Fits easily on your local RTX GPU (or runs on `hf_jobs`).
2. **Probabilistic Price Cones — `amazon/chronos-2`** (Apache-2.0, 120M params):
   - Zero-shot **multivariate + covariate forecasting**: feed SPY price + Session VWAP + GEX + Net Premium to generate calibrated upper/lower probabilistic price cones (p10/p50/p90) instead of guessing where price is heading.
3. **Institutional News Sentiment — `ProsusAI/finbert` & `peyterho/financial-roberta-large-macro-sentiment`**:
   - Replaces crude keyword matching in `news_feed.py` with real 3-class financial/macro sentiment (`positive/negative/neutral`) in ~10ms locally—cutting false news flags dramatically.
4. **Remote GPU Backtesting & RL Execution (`hf_jobs`)**:
   - Offload heavy `vectorbt`/`backtrader` parameter sweeps, walk-forward validation, and `stable-baselines3` RL execution training to Hugging Face remote compute (`hf_jobs`), and store your anonymized trade-diary/backtest parquet datasets privately on HF Hub (`huggingface-datasets`).
5. **Local Ollama + HF GGUF Models**:
   - You already pulled **`hf.co/Mungert/Fin-R1-GGUF:Q4_K_M`** (financial reasoning) + `hermes3:8b`. You can pull any specialized quant/finance GGUF straight from Hugging Face into Ollama at $0/token.

---

## 3. Newly Enabled `unusual-whales` MCP Superpowers (100+ Tools Live)

Beyond the 5 REST endpoints already in `uw_client.py`, the live MCP gives instant access to:
- **7 Official Staff Flow Filters** (`query_internal_flow_knowledge`): `unusually_bullish`, `unusually_bearish`, `put_sells`, `snorlax_ask_flow`, `long_dated_call_bets`, `opening_call_spreads_100k`, `max_loss_high_risk_100k` — with exact `opening: true`, `is_multi_leg: false`, `add_agg_trades: true`, and `excluded_tags` rules.
- **0DTE Expiry Tide (`get_expiry_tide`)** & **Minute-by-Minute Greek Flow (`get_greek_flow_by_ticker`)**: Live Delta/Vega flow and 0DTE-specific tide (huge upgrade for SPY 0DTE calls!).
- **Automated Macro Calendar (`get_market_events`)**: CPI, Jobs, FOMC, Fed speakers, and Earnings with expected moves (`get_upcoming_earnings`) — automates our 15-min macro blackout guardrail.
- **10-Signal Trade Finder (`get_trade_finder`)** & **Strike Ranker (`get_option_stance_ranking`)**: Ranks best setups and best option contracts for a bullish/bearish view.
- **Cross-Asset Correlations (`get_correlations`)** & **Sector Tide (`get_market_sector_tide`)**: Pairs directly with `/correlation-analysis`.
- **Political & Prediction Markets (`get_trump_activity`, `get_recent_congress_trades`, `get_prediction_smart_money`, `get_prediction_insiders`)**: Catches sudden headline/tariff/Fed catalysts fast.
- **Trading Journal & Edge Analytics (`get_my_accounts`, `get_my_holdings`, `get_my_edge`, `get_my_performance`)**: Currently 0 synced accounts — linking your broker to UW Journal unlocks automated win-rate/expectancy breakdowns by DTE, Delta, VIX, and hour-of-day.

---

## 4. Other Available Manus Connectors Worth Enabling (Out of 430 Listed)

*Note: Listed connectors below are currently `disabled` and require your explicit enable + account authorization before use.*

### A. Brokers & Portfolio Sync (Highest Value)
- **Robinhood Trading** (`mcp/http` — `agent.robinhood.com/mcp/trading`): Auto-reads your real Robinhood positions, balances, and fills so you never have to screenshot positions or manually edit `positions.json`.
- **moomoo** (`mcp/http` — `mcp.moomoo.com/mcp`): Cloud backup to your local Moomoo Desktop OpenAPI (`127.0.0.1:22222`).
- **Interactive Brokers / Webull / Alpaca**: Optional if you trade or paper-test there (Alpaca is great for automated paper-trading validation).

### B. Wall Street Market Data, Catalysts & Macro
- **Fiscal** (`api.fiscal.ai/mcp`), **Bigdata.com** (`mcp.bigdata.com`), **S&P Global** (`kfinance.kensho.com`), **FactSet**, **Morningstar**: Institutional earnings, SEC filings, real-time financial news intelligence, and analyst estimates *(subscription/account authorization required where applicable)*.
- **Alpha Vantage**: Technicals, intraday equities, forex, and macro indicators.
- **Kalshi API**: Real-money prediction-market odds on Fed rate cuts, CPI prints, and recession probabilities.

### C. Fast Breaking-News Search & Alert/Journal Automation
- **Exa / Perplexity / Tavily / Firecrawl**: Ultra-fast real-time web/news search for sudden moves (like `ANT` catalysts).
- **Slack / Notion / Google Workspace / n8n / Zapier**: Push alerts to Slack, auto-sync `diary.db` to Notion or Google Sheets, or route custom webhooks.

### D. Already Enabled (No Setup Needed)
- **Unusual Whales** (MCP) — Live
- **Hugging Face** (MCP, `@Asentxia`) — Live
- **Computer Use** (Built-in) — Live (can inspect/assist with TrendSpider or Moomoo Desktop UI with your approval)
