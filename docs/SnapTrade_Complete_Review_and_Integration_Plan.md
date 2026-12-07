# SnapTrade Complete Review & Integration Plan (Options Copilot)

**Reviewed:** 2026-12-04  
**Primary Sources Verified:**
- `https://docs.snaptrade.com/docs/mcp-server`
- `https://docs.snaptrade.com/llms.txt` (complete documentation catalog)
- `https://docs.snaptrade.com/docs/getting-started`
- `https://docs.snaptrade.com/docs/personal-vs-commercial.md`
- `https://docs.snaptrade.com/docs/personal-api-key.md`
- `https://docs.snaptrade.com/docs/authentication-methods.md`
- `https://docs.snaptrade.com/docs/account-data.md`
- `https://docs.snaptrade.com/docs/syncing.md`
- `https://docs.snaptrade.com/docs/realtime-data.md`
- `https://docs.snaptrade.com/docs/tax-lots.md`
- `https://docs.snaptrade.com/docs/trade-detection.md`
- `https://docs.snaptrade.com/docs/webhooks.md`
- `https://docs.snaptrade.com/docs/trading-with-snaptrade.md`
- `https://docs.snaptrade.com/docs/order-impact-and-confirmation.md`
- `https://docs.snaptrade.com/docs/symbology.md`
- `https://docs.snaptrade.com/docs/ratelimiting.md`
- `https://docs.snaptrade.com/docs/build-with-ai.md`
- `https://docs.snaptrade.com/docs/connector-privacy.md`
- `https://docs.snaptrade.com/docs/fix-broken-connections.md`
- `https://docs.snaptrade.com/docs/faq.md`
- `https://support.snaptrade.com/brokerages` (plus individual `Robinhood Agentic Trading` and `Moomoo` pages)

---

## 1. Executive Summary (Why SnapTrade Is a Game-Changer for Us)

**SnapTrade Personal is 100% FREE** for individual accounts (`https://dashboard.snaptrade.com/signup`), and it supports **BOTH Robinhood AND Moomoo** (both Generally Available).

What it immediately solves in our stack (`C:\dev\options-copilot` + `end-of-day-options-audit`):
1. **Ends manual `positions.json` editing:** Automatically pulls real live option holdings (OCC contract symbol, strike, expiry, quantity, avg cost, market value) + buying power + cash directly from Robinhood & Moomoo.
2. **Fixes the #1 gap in our End-of-Day Options Audit (`audits\2026-12-04.md`):** Gives automated **read-only broker fill reconciliation** — exact intraday fills (`getAllAccountOrders` / `getAllAccountRecentOrders` with timestamps, `execution_price`, `BUY_TO_OPEN` / `SELL_TO_CLOSE` legs) plus next-day settled transactions (`getAccountTransactions` with fees, assignments, expirations).
3. **Zero-credential AI visibility via Hosted MCP:** Connect `https://agent.snaptrade.com/mcp/portfolio` (Read-Only, OAuth 2.0 + PKCE) directly into Manus / Cursor / Claude so your AI assistant can inspect your real live positions, cash, buying power, and orders on demand — **without ever seeing your brokerage password, account number, or trading keys**.
4. **Honors Playbook Rule #1 (Human Execution Only):** By choosing the **Read-Only Portfolio MCP** (`https://agent.snaptrade.com/mcp/portfolio`) + Read-Only connections, the AI **physically cannot place, modify, or cancel trades**.

---

## 2. Two Ways to Use SnapTrade Personal (Both Free — Use Both!)

| Capability | Hosted MCP Server (Read-Only) | Personal API Key (Python SDK) |
|---|---|---|
| **Cost** | **Free** (SnapTrade Personal) | **Free** (SnapTrade Personal) |
| **Endpoint / Package** | `https://agent.snaptrade.com/mcp/portfolio` (alias `https://mcp.snaptrade.com/mcp`) | `pip install snaptrade-python-sdk` (`clientId` + `consumerKey`) |
| **Auth** | OAuth 2.0 + PKCE (browser login, revocable anytime in Dashboard -> Settings -> Connected Apps) | `SNAPTRADE_CLIENT_ID` + `SNAPTRADE_CONSUMER_KEY` in local `.env` (NO `userId`, NO `userSecret`, NEVER call `registerSnapTradeUser`) |
| **Best Used For** | Chatting directly with Manus / Cursor / Claude about live positions, cash, orders, portfolio summary | Local Python automation (`engine.py`, `positions.json` auto-sync, `live_trigger_watch.py`, `end-of-day-options-audit` replay & broker reconciliation) |
| **Extra Endpoints vs MCP** | 18 curated read-only tools (account numbers stripped; no `getAllAccountRecentOrders`) | Full read API including `getAllAccountRecentOrders` (lightweight 24h realtime), `getAccountBalancesV2`, `getUserAccountQuotes`, webhooks, and manual connection refresh |
| **Rate Limits (Personal)** | Managed by SnapTrade OAuth | **250 req/min global** + **10 req/min per account** (rolling 60s; check `X-RateLimit-Account-Remaining` / `Reset`) |

> **Important Security Note for Personal API Keys:** Enable **2FA** on your SnapTrade account. Keep `SNAPTRADE_CONSUMER_KEY` strictly in local `.env` (gitignored). Never paste it into chat prompts, browser JS, or logs.

---

## 3. Hosted MCP Servers — Complete Tool Inventory

SnapTrade hosts **two** official MCP servers (Streamable HTTP, OAuth 2.0 + PKCE, Dynamic Client Registration, RFC 7662 introspection):

### A. Portfolio MCP Server (Read-Only — RECOMMENDED FOR US)
- **URL:** `https://agent.snaptrade.com/mcp/portfolio` (legacy alias: `https://mcp.snaptrade.com/mcp`)
- **Scope:** `read` ONLY (cannot place orders, move money, or change settings; strips account numbers & internal user credentials).
- **All 18 Tools:**
  1. `Connections_listBrokerageAuthorizations` — list connected brokerages & check `disabled` status
  2. `AccountInformation_listAllUserAccounts` — list all accounts (`kind`: `investment`, etc.)
  3. `AccountInformation_getUserAccountDetails` — account metadata, sync status, total value
  4. `AccountInformation_getUserAccountBalance` — per-currency cash & buying power
  5. `AccountInformation_getAllAccountPositions` — unified holdings (stocks, ETFs, **options with OCC symbol, strike, expiry, call/put**)
  6. `AccountInformation_getAccountBalanceHistory` — historical account balance snapshots
  7. `AccountInformation_getAllAccountOrders` — **v3 intraday orders** (open, filled, cancelled, multi-leg `legs[]` with `BUY_TO_OPEN`/`SELL_TO_CLOSE`, timestamps, execution prices; up to 90 days)
  8. `AccountInformation_getAccountOrder` — single order status detail
  9. `AccountInformation_getAccountTransactions` — settled historical activities (`BUY_TO_OPEN`, `SELL_TO_CLOSE`, `OPTIONEXPIRATION`, `OPTIONASSIGNMENT`, `OPTIONEXERCISE`, dividends, fees)
  10. `get_portfolio_summary` — aggregated cross-account portfolio summary
  11. `get_income_summary` — dividend/interest income summary
  12. `get_wealth_rank` — benchmark/percentile summary
  13. `list_supported_brokerages` — broker support lookup
  14. `request_connection_link` — generate a secure SnapTrade Connection Portal URL to link or fix a broker
  15. Plus 4 Reference Data tools (currencies, exchange rates, stock exchanges, security types)

### B. Trading MCP Server (DO NOT ENABLE UNLESS YOU OVERRIDE PLAYBOOK RULE #1)
- **URL:** `https://agent.snaptrade.com/mcp/trading`
- **Scope:** `read trade` (21 tools = the 18 portfolio tools + 3 trade tools):
  1. `Trading_previewSimpleOrder` — builds order preview and issues a **5-minute `preview_token`** (note: cost estimate is single-equity only)
  2. `Trading_placeSimpleOrder` — submits order (requires valid `preview_token` from preview step)
  3. `Trading_cancelOrder` — cancels pending order
- **Supported via Trading MCP:** Equities/fractional, single-leg & multi-leg options (broker-dependent), futures (tastytrade). **No crypto orders via MCP.**
- **Why we keep it OFF for now:** Playbook Rule #1 = **Human Execution Only** (human clicks the trade in Robinhood/Moomoo after reviewing AI analysis). You can always add it later as a separate gated step if you ever want preview-only or human-confirmed order staging.

---

## 4. Broker Support Matrix — Robinhood vs Robinhood Agentic vs Moomoo

From `https://support.snaptrade.com/brokerages` and individual institution docs:

| Feature | `ROBINHOOD` (Standard Reporting/FDX) | `ROBINHOOD-AGENTIC` (Robinhood Agentic Trading) | `MOOMOO` (US/CA) |
|---|---|---|---|
| **Status** | Generally Available (US/UK/EU) | Generally Available (US) | Generally Available (US/CA) |
| **Best Role in Our Stack** | **Primary Read-Only Reporting & Audit** (full balances, positions, orders, full transaction history, dividends/transfers/option events, tax lots) | **Only if you ever want API/MCP Trading on Robinhood** (separate OAuth consent; only `agentic_allowed` accounts) | **Moomoo Positions + Backup Live Data / Trade Detection** (note: we already have local Moomoo OpenAPI `127.0.0.1:22222` for zero-latency quotes/charts!) |
| **Options Positions & Orders** | Yes | Yes (open & executed equity + option orders) | Yes |
| **Activities / Transactions** | **Full reporting** (dividends, deposits, transfers, option expirations/assignments/exercises) | **Limited!** Reconstructed from equity fills ONLY — **no option events, no dividends, no deposits/transfers, no tax lots** | Yes |
| **Options Trading Support** | N/A (reporting focus) | Single-leg (`Market/Limit/Stop/Stop-Limit`, Day/GTC, Level 2/3) + Multi-leg 2-4 legs (`Limit` debit/credit, Level 3 margin; no cash/IRA spreads) | Single-leg (`Market/Limit/Stop/Stop-Limit`, Day/GTC) |
| **Connection Duration / Reconnect** | Standard OAuth/FDX refresh | OAuth refresh (duration unspecified) | **30-day token lifecycle** — disconnects every 30 days and requires quick reconnect! |
| **Paid `TRADE_DETECTION` Webhook** | `>= 5 min` interval ($2.50/mo) | N/A | **Every frequency down to `5s`** ($100/mo for 5s; $0.50/mo for 25m) |
| **Notable Caveat** | Use THIS connection for EOD Audit & full portfolio reporting | Separate connection — does NOT replace standard Robinhood reporting | US quotes real-time; CA quotes EOD delayed; US fractional min $5 |

**CRITICAL TAKEAWAY:** When connecting Robinhood in the SnapTrade Dashboard for our read-only cockpit & EOD audit, connect standard **`Robinhood`** (NOT just `Robinhood Agentic Trading`), because `Robinhood Agentic Trading` omits option lifecycle activities (`OPTIONEXPIRATION`/`ASSIGNMENT`), dividends, transfers, and tax lots!

---

## 5. Critical Technical Rules & Gotchas (From Every Doc Page)

1. **Orders vs. Activities (HUGE for End-of-Day Audit at 14:05 MST!):**
   - **Same-day EOD audit (`14:05 MST` right after close):** MUST use **`getAllAccountOrders`** (or Python SDK `getAllAccountRecentOrders(only_executed=True)`). Orders update **intraday** with granular execution timestamps (`time_placed`, `time_executed`), exact `execution_price`, and multi-leg `legs[]`.
   - **Next-day settled audit / ledger (`T+1`):** Use **`getAccountTransactions`** (Activities). Activities update **once daily** and are **delayed by 1 day** on *both* Real-time and Daily plans, often with date-only timestamps — but they include `fee`, `OPTIONEXPIRATION`, `OPTIONASSIGNMENT`, `OPTIONEXERCISE`, dividends, and years of history.
2. **Real-Time vs. Daily Sync Freshness (`realtime-data.md` & `syncing.md`):**
   - Real-time endpoints fetch live holdings on demand, but SnapTrade recommends polling **no more than once per 10 minutes per account** for passive background syncs (and **at least 15s apart** during active checks) to avoid hitting the Personal `10 req/min/account` limit or brokerage throttling.
   - Always check `data_freshness` on `getAccountBalancesV2` and display fetch timestamp rather than assuming real-time.
   - Daily-plan connections sync 1x/day (unspecified time) and emit `ACCOUNT_HOLDINGS_UPDATED` / `ACCOUNT_TRANSACTIONS_UPDATED` webhooks (or manual refresh via `Connections_refreshBrokerageAuthorization`).
3. **Symbology Normalization (`symbology.md`):**
   - Option symbols are ALWAYS normalized to **OCC 21-char format**, e.g. `SPY   220819P00200000` / `AAPL  261218C00240000` (includes `option_type`, `strike_price`, `expiration_date`, `underlying`).
   - That maps cleanly 1-to-1 to our Moomoo option codes (`US.ANT261211C124000`) and Unusual Whales option contracts (`ANT261211C00124000`) with a 10-line parser!
4. **Connection Health & Broken Connections (`fix-broken-connections.md`):**
   - ALWAYS poll `Connections_listBrokerageAuthorizations` and check `disabled == true` before trusting data (especially Moomoo every 30 days!).
   - NEVER create a duplicate connection when one breaks — always use **Reconnect mode** (Dashboard "Fix Connection" or `reconnect=<connectionId>`), which preserves the same `accountId` and historical data.
5. **Webhooks (`webhooks.md` & `trade-detection.md`):**
   - Free webhooks cover connection status (`CONNECTION_BROKEN`, `CONNECTION_FIXED`), daily holdings (`ACCOUNT_HOLDINGS_UPDATED`), and daily transactions (`ACCOUNT_TRANSACTIONS_UPDATED`).
   - Verify authenticity via HMAC-SHA256 `Signature` header using `SNAPTRADE_CONSUMER_KEY` + reject payloads older than 300s (`webhookSecret` is deprecated).
   - `TRADE_DETECTION` (near-real-time fill push webhook, e.g., 5s on Moomoo or 5m on Robinhood) is a **paid add-on** requiring a paid key — **we do NOT need it**, because calling free `getAllAccountRecentOrders` via Personal API Key at EOD (or every 2-5 min during market hours) already stays well under our 10 req/min/account Personal limit!
6. **Tax Lots (`tax-lots.md`):**
   - Paid add-on AND supports **stocks/ETFs/mutual funds only (no options)**. Skip it — not useful for options trading.
7. **Connector Privacy (`connector-privacy.md`):**
   - SnapTrade MCP is stateless, does not train AI models, does not sell personal data, strips account numbers and user secrets, and access can be revoked instantly in `Dashboard -> Settings -> Connected Apps` without unlinking your brokers.

---

## 6. Prioritized Implementation Plan for Chris's Stack

### Phase 1 — Instant Win (5 minutes, $0, Zero Risk)
1. Create a free **SnapTrade Personal** account at `https://dashboard.snaptrade.com/signup` and enable **2FA**.
2. Connect **Robinhood** (standard Read-Only connection) — and optionally **Moomoo** (Read-Only) if you want unified cross-broker balances.
3. Add SnapTrade's **Read-Only Portfolio MCP Server** (`https://agent.snaptrade.com/mcp/portfolio`) to Manus (via Custom MCP Connector) and/or Cursor so AI can read your live holdings, buying power, and intraday orders instantly with OAuth.

### Phase 2 — Automated Local Cockpit & EOD Audit (15 minutes, $0)
1. Generate a **Personal API Key** at `https://dashboard.snaptrade.com/api-key` and save `SNAPTRADE_CLIENT_ID` + `SNAPTRADE_CONSUMER_KEY` into `C:\dev\options-copilot\.env` (gitignored).
2. Install `snaptrade-python-sdk` into `C:\dev\options-copilot\.venv`.
3. Build a clean, read-only local helper `C:\dev\options-copilot\snaptrade_client.py` with 3 core functions:
   - **`sync_positions()`** -> Pulls live Robinhood/Moomoo option holdings via `getAllAccountPositions`, converts OCC symbols to Moomoo/UW format, and updates `positions.json` (preserving your manual `kill_price`, `thesis`, and `trim_zones` fields!).
   - **`get_today_fills()`** -> Calls `getAllAccountRecentOrders(only_executed=True)` + `getAllAccountOrders(days=2)` for same-day fills (`time_executed`, `execution_price`, `BUY_TO_OPEN` / `SELL_TO_CLOSE`, contract qty) and writes them directly into our `end-of-day-options-audit` reconciliation step + `diary.db`!
   - **`check_health()`** -> Checks `listBrokerageAuthorizations` (`disabled == true`) and alerts `ntfy.sh/chris-copilot-42x9a7` if Robinhood or Moomoo ever needs a reconnect (e.g., Moomoo's 30-day refresh).

### Phase 3 — Optional Future Upgrades (Only If Wanted Later)
- **Portfolio Risk Guardrail in `risk_memory.py`:** Auto-pull real live **Buying Power & Net Liquidation Value** from `getAccountBalancesV2` before every trade check so your max-risk-per-trade and daily-loss lockouts use your *exact* live account balance automatically.
- **Keep OFF for now:** Trading MCP (`agent.snaptrade.com/mcp/trading`), `TRADE_DETECTION` paid webhook, and `Tax Lots` paid add-on.
