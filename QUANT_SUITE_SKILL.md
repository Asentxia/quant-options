---
name: options-and-systematic-trading-suite
description: "Comprehensive institutional options trading, quantitative market microstructure, risk management, and algorithmic execution suite."
---

# Institutional Options & Systematic Trading Suite

An end-to-end, production-grade quantitative trading and options analysis suite for US equities, indices, and derivatives. Designed for evidence-backed market analysis, microstructure hygiene, volatility modeling, and disciplined risk management.

---

## 1. Core Operating Mandates

1. **Zero Hallucination on Quotes & Derivatives**:
   - Option pricing, bid-ask spreads, implied volatility (IV), Greeks, and open interest must come exclusively from verified market feeds or explicit user input.
   - If market data is stale or missing, mark as `STALE / UNKNOWN`. Never guess contract premiums or Greeks.
2. **Derivatives Over Equities**:
   - Never evaluate an option trade based solely on a 2D stock chart. Changes in Implied Volatility (Vega) and Dealer Gamma Exposure (GEX) frequently overpower underlying equity moves.
3. **Execution Hygiene (Robinhood Limit Walking)**:
   - Market orders on options are strictly prohibited.
   - Limit orders must be pegged to the NBBO mid-price and walked by `$0.01` increments toward the natural side, never crossing a pre-calculated `1.5%` maximum spread slippage ceiling.
4. **Hard Risk Governance**:
   - Single-trade risk is strictly capped at `1.0% to 2.0%` of total portfolio equity.
   - Cumulative daily drawdown stop is `3.0% to 4.0%` of account equity (triggers an immediate trading halt).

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
- `rl-execution/`: Reinforcement learning execution policies and optimal order routing.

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

### Workflow 3: Robinhood Limit Order Walking Execution
When formulating order execution:
1. Submit initial limit order at the exact NBBO Mid-Price.
2. If unfilled after 5 seconds, walk limit order by `$0.01` toward natural side.
3. Enforce maximum slippage ceiling of `1.5%` of contract value. If still unfilled, cancel and walk away.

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

## 4. Execution Guidance
- Step 1: Submit Limit Order @ $... (Mid-Price). Wait 5 seconds.
- Step 2: Walk by +$0.01 if unfilled.
- Max Slippage Ceiling: $... (Do not cross beyond this price).
```
