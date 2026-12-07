# Quant Options Assistant (`Asentxia/quant-options`)

AI-assisted U.S. options situational-awareness cockpit, live position monitor ("Bodyguard"), Unusual Whales institutional flow scanner, SnapTrade read-only broker sync (Robinhood + Moomoo), and deterministic End-of-Day Options Self-Audit stack.

**Playbook Rule #1 — Human Execution Only:** Every brokerage integration in this repository is strictly **read-only**. This stack never places, modifies, or cancels live orders.

---

## Core Architecture

| Component | File(s) | Purpose |
|---|---|---|
| **Quant Market Engine** | `engine.py`, `causal_moves.py`, `news_feed.py` | Live Moomoo OpenAPI (`127.0.0.1:22222`) + free RSS news + VWAP/SD bands, MTF alignment, GEX walls, health score, and hard **Kill-Price** calculation. |
| **Unusual Whales Flow** | `uw_client.py`, `alert_daemon.py` | Institutional sweeps, net premium, Market Tide, and 4-Gate A+ setup alerts. |
| **Live Position Bodyguard** | `live_check.py`, `watch.py`, `live_trigger_watch.py`, `notifier.py` | Strict 1-verdict monitoring (`Intact`, `Pullback-normal`, `Consolidating`, `Warning`, `Invalidated`, `Unknown`) with iPhone push alerts (`ntfy.sh`). |
| **SnapTrade Broker Sync (Read-Only)** | `broker_snaptrade.py` | Free SnapTrade Personal API (`snaptrade-python-sdk 13.4.20`): auto-sync `positions.json` (preserving manual `kill_price`/thesis), live V2 balances & buying power, intraday EOD fills + T+1 transactions, broken-connection watchdog, and **free 1-year equity curve** (`get_account_balance_history`). |
| **Risk, Sizing & Tilt Memory** | `risk_memory.py` (`diary.db` local/ignored) | Max 1–2% risk sizing, -3% daily drawdown halt, 5-trade cap, 10-min revenge-trade cooldown, and live equity auto-lookup. |
| **AI Verdict Router** | `ai_router.py` | Local Ollama + Gemini fallback structured verdict generation. |
| **End-of-Day Self-Audit** | `skills/end-of-day-options-audit/` | Deterministic zero-lookahead 1m/5m/15m post-delivery replay, outcome vs. process grading, broker fill reconciliation, and PBO/CSCV anti-overfitting discipline. |
| **Trading Playbook & Skills** | `.cursor/rules/playbook.mdc`, `skills/`, `docs/` | Non-negotiable execution rules, TrendSpider Master Playbook, and synced quantitative trading skills. |

---

## Quick Start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Fill in your keys in .env (NEVER commit .env)
```

### SnapTrade Read-Only CLI Commands

```powershell
python broker_snaptrade.py status          # API status + broken connection check
python broker_snaptrade.py health --notify # Alert phone if Moomoo/Robinhood needs reconnect
python broker_snaptrade.py balances        # Live Net Value, Cash, Buying Power (Balances V2)
python broker_snaptrade.py positions       # Live unified holdings (stocks + OCC options)
python broker_snaptrade.py sync-positions  # Sync live options into positions.json (keeps kill_price)
python broker_snaptrade.py fills           # Today's intraday fills + T+1 settled transactions (for EOD Audit)
python broker_snaptrade.py equity-curve    # Free 1-year equity curve + max drawdown stats
```

> **Enable Free 1-Year Equity Curve:** Toggle on **Account Balance History** (free) in your SnapTrade Dashboard under **Add-ons** (`https://dashboard.snaptrade.com/add-ons`).

### Live Trading & Audit Commands

```powershell
python live_check.py SPY "731C 0DTE"       # Instant ELI5 verdict card
python watch.py                            # Live check all positions in positions.json
python -m unittest discover -s tests       # Run unit tests
```

---

## Security Rules

- `.env`, `diary.db`, logs, and local state files are strictly `.gitignore`d and never pushed to GitHub.
- `broker_snaptrade.py` uses **SnapTrade Personal API Key** (`SnapTradeAuth.personal_api_key`) with zero `user_id`/`user_secret` handling and zero trading endpoints.
- SnapTrade Hosted MCP Server uses the **Read-Only Portfolio endpoint** (`https://agent.snaptrade.com/mcp/portfolio`) via OAuth 2.0 + PKCE.
