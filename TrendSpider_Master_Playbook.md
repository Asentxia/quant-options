# TrendSpider Master Playbook (2026 Edition)
*Tailored for Chris's Options Cockpit: TrendSpider + Unusual Whales + Moomoo OpenAPI + Manus*

---

## 1. The Optimal Role Split (Maximum Edge, Zero Noise)

Use each tool ONLY for what it does best:
1. **TrendSpider** -> **Visual Charting + Cloud Multi-Factor Alerts + Raindrop Volume + AVWAP + Backtesting + Sidekick Chart/Filing AI**.
2. **Unusual Whales** -> **Deepest Real-Time Options Flow, Market Tide, GEX Walls & Gamma Flip** (cleaner than TrendSpider's options widget).
3. **Moomoo OpenAPI + Local `engine.py` / `live_trigger_watch.py`** -> **Live Option Bid/Ask, Spreads, Greeks, Robinhood Limit-Walk Ceiling & 15s Closed-Bar Bodyguard**.
4. **Unified Phone Alert Pipe** -> Both TrendSpider Cloud Webhooks and your local Python watcher fire into **`https://ntfy.sh/chris-copilot-42x9a7`**.

---

## 2. All High-Edge TrendSpider Capabilities (Verified Late 2026)

### A. Sidekick AI ("Workbot" — Not Just a Chatbot)
- **Sees your workspace:** Active chart, indicators, drawings, watchlists, backtests, and connected SignalStack holdings (read-only).
- **Zero-internet verified data lake:** Live/historical prices (Stocks, Options, Futures, Crypto, Breadth, Composites), **Fiscal.ai** fundamentals + **Segments & KPIs**, SEC 10-K/10-Q filings, **Earnings Call Transcripts**, **Unusual Options Flow**, **Dark Pool**, **Short Volume**, **Insider & Congressional trades**, **FRED macro data**, and **Seasonality**.
- **5 Power Words that trigger real actions inside TrendSpider:**
  1. `"Scan..."` — Builds, runs, saves, and schedules live scans (even on a pasted ticker list).
  2. `"Set alerts..."` — Deploys up to **20 live Multi-Factor / Dynamic Alerts** in one message.
  3. `"Add..."` — Draws horizontal lines, shaded zones, and vertical arrows right on your chart, or organizes/color-tags watchlists.
  4. `"Code..."` — Writes custom **JavaScript indicators** directly in TrendSpider.
  5. `"Go deep..."` — Spawns **parallel sub-agents** across technicals, flow, filings, fundamentals, and macro, then synthesizes one verdict.
- **2026 Models:** `Opus 5.5`, `GPT 6.2 Astra`, `Gemini 4 Carbon/Hydrogen` (Plus/Max) + `Sonnet 4.6`, `GPT 6.2 Sol`, `Gemini 3.1` (all plans).
- **Message-Saving Rule:** Sidekick bills per *message sent* (25/mo free; 100/300/1000 paid). Always chain **Scan -> Rank -> Draw -> Set Alerts** in ONE message!

### B. Best Sidekick Personas (Pick BEFORE Starting a Chat)
| Persona | Best Use Case |
|---|---|
| **Karen (The Skeptic)** | **#1 Anti-FOMO / Anti-Tilt Weapon.** Paste your trade idea and let her rip apart every flaw before you risk money. |
| **Simon / Sheldon (Data Dude)** | **Fastest Intraday Reads.** Short tables, raw numbers, zero storytelling fluff. |
| **Wall Street Dominator** | **0DTE / Options Flow / Gamma Pinning / Momentum.** Speaks active trader flow language. |
| **Neutral Analyst** | Clean daily chart & catalyst checks. |
| **Graham / Warren** | Longer-term swings, earnings quality, valuation. |

### C. Charting Superpowers Most Traders Miss
- **Raindrop Charts™:** Splits each candle into Left Half (1st half of bar) vs Right Half (2nd half) weighted by volume. A thick bottom bulge on a pullback = institutional absorption (bullish); a hollow/top-heavy drop = real distribution.
- **Multi-Timeframe (MTF) Analysis on ONE Chart:** Overlay 15m/Daily VWAP, 50/200 SMA, or trendlines directly on your 5m execution chart.
- **Auto-Anchored VWAP & AVWAP Pinch:** Auto-anchor VWAP to Market Open, Earnings, Gaps, or Swing Highs/Lows. When an upper + lower AVWAP pinch together, explosive volatility expansion follows.
- **Automated Trendlines, Heatmaps & Candlestick Recognition:** Removes drawing bias — use Heatmap S/R to spot major confluence zones fast.
- **NEW Nov 2026 Composite Symbols (Math + Ternary Breadth):** Type formulas directly into the symbol search box!
  - Live Semi / Tech Breadth Gauge: `=(SPY.CHG > 0 ? 1 : 0) + (QQQ.CHG > 0 ? 1 : 0) + (NVDA.CHG > 0 ? 1 : 0) + (AMD.CHG > 0 ? 1 : 0) + (SMH.CHG > 0 ? 1 : 0)`
  - Relative Strength Line vs Sector: `=AMD.C / SMH.C` or `=SNOW.C / QQQ.C`
  - Live RVOL Ratio: `=AMD.V / SMA(AMD.V, 20)`

### D. Cloud Alerts, Webhooks & Automation
- **Dynamic Price Alerts:** Attach alerts directly to a moving VWAP, EMA, or trendline (with optional bounce/break-through/touch sensitivity + **Extended Hours support**).
- **Multi-Factor Alerts:** Only fire when **multiple conditions across multiple timeframes** are true simultaneously (e.g., 5m closes below VWAP + 5m Volume > 1.5x avg + 15m below 9 EMA). Cuts false alerts by 80%+.
- **Direct Webhook to Your iPhone (`ntfy.sh`):**
  1. Click **User Icon (top-right) -> Account & Settings -> Notifications**.
  2. Enable **Webhook** and paste: `https://ntfy.sh/chris-copilot-42x9a7`
  3. Put this template in any alert's **Description / Note**:
     `TS ALERT: %alert_name% | %alert_symbol% @ $%last_price% (%price_action_event%)`
  4. Result: Instant cloud push notifications to your phone **even when your Windows PC is asleep!**

### E. Backtesting & Quant Validation
- **Group Strategy Tester (formerly Variance Explorer):** Test your exact VWAP/EMA breakout rule across your ENTIRE watchlist at once. Keep only the tickers with high win rate & profit factor; drop the choppy losers!
- **ML Quant Lab (formerly AI Strategy Lab):** Train KNN / Random Forest models to predict fixed Risk:Reward setups (e.g., +1.5% TP before -0.5% SL) and inspect the **Confidence % vs Win Rate** curve before trusting any signal.
- **Custom JavaScript Indicators:** Ask Sidekick `"Code a custom JS indicator..."` to plot your exact rules (Session VWAP + 1.5 ATR Chasing Guardrail Bands + Kill-Price).

---

## 3. Step 1 (Do Today): Paste This Into Sidekick's **Custom Root Prompt**
*Settings -> Sidekick -> Custom Root Prompt (runs automatically on every chat):*

```text
I am an active US options trader (5m execution, 15m/Daily trend context, MST timezone).
Always reply in the shortest, simplest ELI5 TL;DR bullet format possible — mobile-scannable, zero fluff, tables when comparing tickers.
Follow this strict decision hierarchy:
1) News / Earnings (<5 sessions = block) / Macro Catalysts first
2) Closed-bar Price Structure & Session VWAP (wicks never count as breaks; flag chasing if >1.5 ATR from VWAP)
3) Major Options OI / Gamma Walls & Expected Move
4) Unusual Options Flow & Volume Confirmation (confirm/veto only — never override price).
For any active position, always give ONE verdict (Intact | Pullback-Normal | Consolidating | Warning | Invalidated), 1-line why, exact Kill-Price, and what flips it.
```

---

## 4. Step 2: Set Your 4 One-Click **Custom Quick Prompt Buttons**

1. **Button 1 — Morning Market Map:**
   `Give me a 5-line morning brief: macro/FRED rates, leading vs lagging sectors, biggest news movers on my list, and top 3 liquid setups for calls or puts.`
2. **Button 2 — Live Scalp Hunter:**
   `Scan my list on the 5m and 15m: price within 1.2 ATR of Session VWAP, volume > 1.3x avg, trend aligned on 5m+15m, and unusual options flow confirming. Rank top 5 in a table with exact trigger and Kill-Price.`
3. **Button 3 — Chart + OI Walls Drawer:**
   `Analyze my current chart. Draw horizontal lines for the 2 strongest support levels, 2 strongest resistance levels, and top 2 options OI magnet strikes for the next expiration. Label each cleanly.`
4. **Button 4 — Anti-Tilt Reality Check (Run with Karen persona!):**
   `Roast this trade idea on my current chart. Give me the top 3 reasons it could fail right now (news, earnings, resistance, stretched from VWAP, weak volume, or opposing options flow).`

---

## 5. High-Edge Copy-Paste Sidekick Power Prompts

### A. Build Your Custom Anti-Chasing VWAP Indicator (JS Code)
```text
Code a custom JavaScript indicator for the 5-minute chart that plots:
1) Session VWAP (reset at 9:30 AM ET)
2) Upper and Lower "No-Chase" bands at VWAP + 1.5 ATR(14) and VWAP - 1.5 ATR(14) as dashed gray lines
3) Highlight candles in bright color when volume is > 1.5x the 20-bar average.
Keep it clean and uncluttered.
```

### B. Deploy 20 Watchlist Protection Alerts in ONE Message
```text
Set multi-factor alerts on my list (5m timeframe) that fire ONLY when a closed 5m candle breaks above or below Session VWAP with volume > 1.5x the 20-bar average. Keep the note short with symbol, direction, and price.
```

### C. Unusual Options + Price Confluence Scan
```text
Show me unusual single-leg OTM options trades in the last 2 hours above $300k premium on liquid US stocks. Cross-check against price vs Session VWAP and relative strength vs SPY. Return a ranked table of the top 5 where flow and trend agree (skip any ticker with earnings in the next 5 sessions).
```

### D. Multi-Agent Deep Research Before Taking a Swing (7–30 DTE)
```text
Go deep on [TICKER]. Check: (1) earnings date & last quarter's guidance tone from the transcript, (2) 4-quarter revenue/margin trend, (3) insider/congressional trades in 60 days, (4) unusual options flow & expected move this week, (5) daily + 15m technical trend & key S/R levels. End with a 3-line Bull Case, Bear Case, and exact Kill-Price.
```

### E. Group Backtest Audit (Find Which Tickers Actually Respect Your Setup)
```text
Analyze my current Group Strategy Tester results. Rank which tickers on my watchlist actually have a profit factor > 1.5 and win rate > 50% on this VWAP/EMA strategy, flag any signs of overfitting, and tell me which choppy tickers to remove from my watchlist.
```

---

## 6. Cleanest 5-Minute Options Chart Setup in TrendSpider (Zero Clutter)

- **Chart Type:** Toggle between **Hollow Candles** (normal) and **Raindrop Charts™** (to verify if a pullback is real institutional absorption or fake).
- **Indicators (Max 4 — No Spaghetti!):**
  1. **Session VWAP** (Anchored at 9:30 AM ET open)
  2. **9 EMA + 21 EMA** (short-term trend & bounce guide)
  3. **MTF Overlay:** Daily 50 SMA & Previous Day High/Low (PDH/PDL)
  4. **Volume with 20-bar Moving Average** (bottom panel)
- **Right Sidebar Widgets:** Unusual Options Widget + News + Earnings Calendar (resize vertically as needed).
- **Bottom Panel (Optional):** Segments & KPIs / Company Comparison (only for swing research — keep collapsed during live scalping!).
