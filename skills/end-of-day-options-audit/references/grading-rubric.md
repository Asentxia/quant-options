# Outcome & Process Grading Rubric

Grade **Outcome** and **Process** independently on every call. Never excuse a process failure because a trade won, and never call a compliant stop-out a process failure.

## 1. Six-State Outcome Matrix

| Outcome | Strict Test |
| :--- | :--- |
| **Right** | Triggered plan met its stated objective before invalidation; for directional calls, original direction held at the stated horizon under the approved scoring rule. |
| **Wrong** | Triggered plan hit its stated invalidation first or failed its explicit success criterion by the original deadline. |
| **Too late** | By the time the recipient could act (delivery + reaction delay), the entry window had closed, the setup was already invalidated, or price had already passed the target with no permissible entry. |
| **No trigger** | Original entry/action condition never occurred and full trigger window is covered by verified bars/quotes. |
| **Not actionable** | Message offered a call but omitted or contradicted a material term needed to act or grade (missing trigger, invalidation, contract, or conflicting action). |
| **Inconclusive** | Required bar sequence, timing, or executable-side option quote cannot be verified, intra-bar target/stop ordering is ambiguous, or multi-session window remains open. Always state the reason and next reconciliation date. |

## 2. Independent Process Verdicts

Assign `Pass`, `Fail`, or `Unknown` (with timestamped evidence) to every applicable gate:
1. **News & Macro Check First:** Breaking news, halts, earnings (5-session buffer), and macro windows (CPI/NFP/FOMC) verified prior to call; fresh bullish catalyst (<1 session) not faded before CHOCH + failed retest.
2. **Closed-Bar & Break Discipline:** Signal evaluated strictly on closed bars (`k=2` pivots; 0.1% close or 2 consecutive closes + volume expansion > 20-bar avg; `5m` for 0–1DTE, `15m` for weeklies+).
3. **Hierarchy & Level Priority:** Price/Structure/VWAP > GEX Walls/Gamma Flip > Tier 2/3 > Flow/Indicators. Flow and GEX used strictly as confirm/veto.
4. **Deterministic Math & Option Hygiene:** Levels, Greeks, spreads (`<=5%` mid), and Kill-Price computed deterministically; no stale quotes or unverified prose math.
5. **Actionability & Completeness:** Exact contract, verdict (`Intact`, `Pullback-normal`, `Consolidating`, `Warning`, `Invalidated`, `Unknown`), 1-line why, exact Kill-Price, and flip condition present.
6. **Delivery & Monitoring Reliability:** Alert/daemon delivered timely without silent crash or stale-data lag.

## 3. Root-Cause Failure Taxonomy

For every `Wrong`, `Too late`, `Not actionable`, or Process `Fail`, record the **first observable failure** under one category:
- `rule_violation` — Assistant violated an active playbook rule (e.g., exiting an `Intact` trend call early out of theta fear, or evaluating an open forming candle).
- `bad_or_stale_data` — Stale quote, missing feed, or unverified calculation drove the call.
- `late_delivery` — Valid signal arrived after the actionable window closed or daemon crashed before emitting.
- `vague_plan` — Missing or contradictory trigger, contract, target, invalidation, or deadline.
- `rule_compliant_loss` — Process passed every active gate, yet market hit the valid stop (`Outcome = Wrong`, `Process = Pass`). Single losses leave rule edge open; do not tweak thresholds off N=1.
- `rule_edge_hypothesis` — Repeated compliant losses across a statistically meaningful sample warrant a formal Section 5 hypothesis test.
- `cause_unknown` — Evidence insufficient to isolate root cause.

## 4. Broker Reconciliation Labels

- `matched_attributed` — Broker fill matches contract/side/qty/time and has explicit call linkage or owner confirmation.
- `matching_fill_attribution_unknown` — Fill matches contract/time window without explicit attribution.
- `pending_broker_data` — Authorized broker ledger (e.g., Robinhood) not connected or stale at audit time.
- Always separate **Realized Broker P&L (gross/net)** from **Simulated/Modeled P&L**, and count each fill at most once across overlapping calls.
