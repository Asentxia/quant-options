---
name: options-and-systematic-trading-suite
description: "Comprehensive institutional options trading, quantitative market microstructure, risk management, and algorithmic execution suite."
---

# Institutional Options & Systematic Trading Suite

An end-to-end, production-grade quantitative trading and options analysis suite for US equities, indices, and derivatives. Designed for evidence-backed market analysis, microstructure hygiene, volatility modeling, and disciplined risk management.

---

## 1. Core Operating Mandates

0. **Human Execution Authority Only (Non-Negotiable — see `docs/AUTHORITY.md`)**:
   - Virtuoso is a standalone read-only research and decision-support system.
   - NEVER place, stage, route, modify, walk, cancel, sign, or settle live or paper brokerage orders.
   - All sizing, slippage, and liquidity outputs are advisory reference calculations for human review only.
   - If required inputs (such as verified account equity or quotes) are missing or stale, fail closed (`DATA_UNAVAILABLE` / `UNKNOWN`). Never assume `$10,000` default equity.
1. **Zero Hallucination on Quotes & Derivatives**:
   - Option pricing, bid-ask spreads, implied volatility (IV), Greeks, and open interest must come exclusively from verified market feeds or explicit user input.
   - If market data is stale or missing, mark as `STALE / UNKNOWN`. Never guess contract premiums or Greeks.
2. **Derivatives Over Equities**:
   - Never evaluate an option trade based solely on a 2D stock chart. Changes in Implied Volatility (Vega) and Dealer Gamma Exposure (GEX) frequently overpower underlying equity moves.
3. **Liquidity & Slippage Reference (Manual Human Execution Only)**:
   - Evaluate bid-ask spread hygiene (`<= 5.0%` of mid, or `<= $0.10` under `$2.00`) and compute NBBO mid and reference ceiling (`1.5%` spread drag benchmark) for manual human inspection only.
   - Automated order submission, walking, or cancellation is strictly prohibited.
4. **Hard Risk Governance (Advisory Deterministic Guardrails)**:
   - Single-trade risk is strictly capped at `1.0% to 2.0%` of verified account equity (when equity is unavailable, sizing fails closed).
   - Cumulative daily drawdown stop is `3.0% to 4.0%` of verified account equity (advisory halt).

---

## 2. Included Curated Modules & Capabilities

This suite packages 37 specialized quantitative skills located in the `skills/` directory:

### A. Options Derivatives, Greeks & Volatility
- `options-pricing/`: Black-Scholes analytical formulas, Greeks (Delta, Gamma, Vega, Theta), and implied volatility solvers.
- `volatility-modeling/`: Implied vs. Realized volatility, historical volatility estimation, volatility surfaces, and skew analysis.
- `fixed-income/` & `yield-analysis/`: Macro interest rate modeling, yield curves, and risk-free discount rates.

### B. Market Microstructure, Liquidity & Execution
- `market-microstructure-traditional/` & `market-microstructure/`: Order book dynamics, bid-ask spread decomposition, inventory risk, and adverse selection.
- `slippage-modeling/`: Spread drag calculations, market impact estimation, and limit order fill modeling.
- `liquidity-analysis/`: Top-of-book depth, turnover velocity, and volume-weighted execution.
- `rl-execution/`: **[QUARANTINED — DO NOT USE FOR LIVE/PAPER EXECUTION]** Offline execution-routing research only; barred by `docs/AUTHORITY.md`.

### C. Risk Management, Sizing & Capital Preservation
- `risk-management/`: Portfolio Value-at-Risk (VaR), Conditional VaR, drawdown throttling, and stress testing.
- `position-sizing/`: Fixed fractional sizing, volatility parity, and maximum loss budgeting.
- `kelly-criterion/`: Mathematical Kelly criterion, half-Kelly, and quarter-Kelly position allocation to prevent risk of ruin.
- `exit-strategies/`: Dynamic trailing stops, time stops (theta cliff defense), and technical invalidation rules.

### D. Technical Analysis, Geometry & Indicators
- `trading-visualization/`: Chart plotting, multi-timeframe overlays, and equity curve visualizers.
- `ta-lib/`: Reference technical indicators (ATR, ADX, Bollinger Bands, Keltner Channels, Moving Averages).
- `pandas-ta/` & `custom-indicators/`: Custom algorithmic indicators, momentum oscillators, and volume analysis.
- `ohlcv-processing/`: Resampling, synthetic bar generation, and causal data cleaning without lookahead bias.

### E. Market Regimes, Forensics & Strategy Research
- `regime-detection/`: Markov regime-switching models, volatility clustering, and trend vs. consolidation classifiers.
- `mean-reversion/`: Cointegration, pairs trading, and statistical mean-reversion channels.
- `feature-engineering/` & `signal-classification/`: Machine learning feature pipelines and quantitative signal scoring.
- `sentiment-analysis/`: Financial text sentiment, news classification, and catalyst scoring.
- `strategy-framework/`: Modular strategy design patterns.
- `backtrader/` & `vectorbt/`: Event-driven and fast vectorized backtesting engines.
- `walk-forward-validation/`: Out-of-sample testing, rolling parameter optimization, and lookahead leakage prevention.

### F. Performance Attribution, Journaling & Tax Optimization
- `portfolio-analytics/`: Sharpe ratio, Sortino ratio, Calmar ratio, maximum drawdown, and win-rate analysis.
- `trade-journal/`: Structured trade logging, mistake tracking, and setup attribution.
- `trade-accounting/`: Double-entry transaction bookkeeping and cash flow tracking.
- `cost-basis-engine/`: FIFO, LIFO, and specific lot identification.
- `wash-sale-detection/`: US IRS wash-sale rule tracking across identical and substantially identical contracts.
- `tax-loss-harvesting/` & `tax-liability-tracking/`: Capital gains optimization and tax liability estimation.
- `regulatory-reporting/`: Trade compliance records and audit trails.

---

## 3. Standard Operational Workflows

### Workflow 1: Pre-Trade Options Audit & Sizing
When the user asks to evaluate an options setup or strike:
1. Parse the underlying symbol, spot price, option contract strike, expiration date, and bid/ask quotes.
2. Audit spread width: Rejection if `(Ask - Bid) / Mid > 5.0%` (or `> $0.10` for contracts sub-$2.00).
3. Compute Black-Scholes Greeks: Delta, Gamma, Vega, Theta, and implied volatility.
4. Calculate maximum loss, breakeven price, and modeled reward-to-risk ratio.
5. Apply Kelly criterion and account sizing limits (`1.0% - 2.0%` max risk).

### Workflow 2: Intraday Regime & Position Vitality Check
When reviewing an active position or market chart:
1. Categorize price action into:
   - **Healthy Pullback**: Low relative volume, holds above 21 EMA / Session VWAP. (Action: Hold position).
   - **Consolidation Squeeze**: Bollinger Bands inside Keltner Channels, volume compression. (Action: Await breakout expansion).
   - **Institutional Distribution**: Volume expansion on down bars, negative cumulative delta, structural break. (Action: Exit immediately).
2. Calculate the **Factor-Deduction Health Score (100 -> 0 pts)** based on rule breaches.

### Workflow 3: Manual Liquidity & Slippage Reference Card (Advisory Only)
When evaluating contract liquidity for human review (NO order placement, staging, modification, or cancellation):
1. Display verified NBBO bid, ask, mid-price, and spread percentage.
2. Compute deterministic reference limit benchmark (NBBO mid) and `1.5%` maximum spread-drag ceiling for offline/manual reference.
3. Flag wide spreads (`> 5.0%` of mid or `> $0.10` sub-$2.00) as `RISK_BLOCKED` / advisory liquidity warnings. Any brokerage action is performed solely by the human owner outside Virtuoso.

---

## 4. Reporting Template

Deliver analysis in this clean, structured format:

```markdown
# Options Intelligence Brief: [SYMBOL] [CONTRACT]

## 1. Market Regime & Volatility
- Spot: $... | Macro Regime: [Contango / Backwardation]
- Implied Volatility: ...% | IV Rank: ...%
- Spread Recommendation: [Vertical Debit Spread / Outright Long]

## 2. Quantitative Greeks & Liquidity
- Bid: $... | Ask: $... | Mid: $... (Spread Width: ...% - [PASS / REJECT])
- Delta: ... | Gamma: ... | Daily Theta: -$... | Vega: $...
- Open Interest: ... | Volume: ... (Liquidity Status: [PASS / REJECT])

## 3. Position Sizing & Invalidation
- Recommended Position Size: ... contracts (Max Risk: $... / ...% of account)
- Hard Invalidation Stop: $... (Exit immediately if 15m candle closes past this level)
- Modeled Reward-to-Risk: ...:1 (Minimum 1.5:1 required)

## 4. Manual Liquidity Reference (Advisory Only — Human Execution Required)
- Reference NBBO Mid: $...
- Max Modeled Spread-Drag Ceiling (1.5%): $...
- Authority Notice: Research reference only. No brokerage orders are staged, routed, modified, or canceled by Virtuoso.
```
