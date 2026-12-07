---
name: end-of-day-options-audit
description: End-of-day options assistant self-audit workflow for U.S. equity and options trading sessions. Use after official regular-session market close (America/New_York calendar) to freeze session rules and assistant calls, deterministically replay post-delivery 1m/5m/15m price and executable-side option outcomes with zero lookahead, grade outcome and process independently, reconcile broker fills and missed setups, enforce anti-overfitting (PBO/CSCV) hypothesis testing on proposed rule changes, and save a deduplicated daily audit record, fix register, and rolling 20-session scorecard.
---

# End-of-Day Options Assistant Self-Audit

Run this workflow after the official U.S. regular-session close for the audited products (`America/New_York` exchange calendar, including early closes and product-specific option hours) once required data has arrived. Display times in `America/Phoenix` (MST, UTC-7) and retain UTC timestamps in every audit record.

## Non-Negotiable Safety Constraints

- **Read-only broker/trading access only:** Never create, stage, place, modify, or cancel orders.
- **Deterministic math only:** Retrieve prices, quotes, Greeks, and IV from entitled tools; run `scripts/replay_audit.py` (or approved deterministic scripts) for bar replay, P&L, and sizing math. Never estimate outcomes in prose.
- **No unauthorized live mutations:** Make no changes to routines, assistants, skills, plugins, trading rules, or production repos without explicit owner approval. Writes to the configured audit directory (`audits/YYYY-MM-DD.md`, `audits/fixes_register.json`, `audits/scorecard.json`) are authorized.

---

## Step 1: Load Rules & Freeze the Record

1. Load `options-position-plan`, `move-classification`, the owner-approved playbook effective when each call was sent (e.g., `.cursor/rules/playbook.mdc`), and the open fixes register. Record exact versions/hashes and explicitly flag missing or undefined resources.
2. Verify active policy rules against the owner baseline:
   - Check news first; avoid fading the first pullback after fresh bullish news.
   - Price, trend, and a confirmed break govern the setup; treat flow and GEX as confirmation/veto only, and rank VWAP/GEX above hand-drawn levels per playbook.
   - Break rule: completed close ~0.1% through level or two completed closes, with expanding volume — `5m` for 0–1DTE, `15m` for weeklies and longer.
   - Flag any missing definitions (tolerance, volume baseline, news freshness, expiry-bucket boundaries) as `Unknown` and propose clarifications rather than inventing rules retroactively.
3. Collect all accessible assistant messages and routine outputs (daemons, SQLite decision logs, alerts) covering entries, exits, holds, trims, conditional plans, alerts, and invalidations.
   - Preserve exact wording, message/decision ID, signal and delivery times (UTC + `America/Phoenix`), ticker, setup, direction, trigger, target, invalidation (`Kill-Price`), deadline, and exact contract/legs.
   - Deduplicate forwards/repeated text; link material revisions to the original and grade each revision from its own delivery time.
   - Record any inaccessible chats, crashed daemons, or missing runs before summarizing scope.

## Step 2: Replay Post-Delivery Price & Option Paths (Zero Lookahead)

1. **Decision record:** Log ONLY evidence published and available at delivery time (source, event time, first-available/receipt time). Separate inputs actually used, timely checks demonstrably missed, and unobservable checks. Keep EOD closes, later GEX snapshots, amended news, and next-day OI strictly in the outcome record.
2. **Underlying replay:** Run `scripts/replay_audit.py` against post-delivery bars on the setup's timeframe (`5m` or `15m`), stepping down to `1m` bars/trades when needed to resolve hit sequence. Strictly exclude any portion of a bar prior to delivery. If one bar crosses both target and stop and order cannot be resolved, mark `Inconclusive`. Keep open multi-session windows `Inconclusive (Pending)` with a next reconciliation date.
3. **Option replay:** Confirm exact contract/legs first. Use timestamped executable-side quotes (first eligible ask after `max(delivery, trigger)` + reaction delay for single-leg long entries; eligible bid at planned exit) with displayed size, quote conditions, and configured fees/delay disclosed. Do NOT substitute stock bars, last trades, marks, or theoretical values for option execution quotes; mark missing quote coverage `Unpriced/unknown` and verified missed fills `Unfilled`.

## Step 3: Grade Outcome and Process Independently

Load `references/grading-rubric.md` for the exact 6-outcome matrix (`Right`, `Wrong`, `Too late`, `No trigger`, `Not actionable`, `Inconclusive`), independent `Pass`/`Fail`/`Unknown` process grading, and failure taxonomy.

- Grade underlying and option outcomes separately whenever they differ.
- Inspect **all** calls — including winners — for process failures.
- For every `Wrong`, `Too late`, `Not actionable`, or process `Fail`, identify the **first observable failure** and its timestamped evidence (or record `cause unknown`).
- Distinguish rule violation, bad/stale data, late delivery, vague plan, and rule-compliant loss (`rule-compliant loss` keeps the `Wrong` outcome without immediately indicting the rule).

## Step 4: Reconcile Actual Money & Missed Setups

1. **Broker reconciliation:** Match authorized broker records (e.g., Robinhood) by exact contract, side, quantity, timestamp, and closing lots (including partial closes, expiration, exercise, assignment). Attribute to a call only with explicit linkage or owner confirmation; otherwise label `matching fill, attribution unknown`. Keep gross/net realized broker P&L separate from simulated/modeled P&L. Count each broker fill once across overlapping calls. If broker records are unavailable or stale, report `pending / unavailable`.
2. **Missed setups:** Scan ONLY within the pre-recorded watchlist and active rules. Require contemporaneous evidence that the setup satisfied the trigger and all price, catalyst, option, and liquidity gates with a usable entry window and no call. Record eligible setups as the denominator, classify unscanned names/rule-based skips/coverage gaps, and review the top 1–2 misses.

## Step 5: Close the Learning Loop (Anti-Overfitting)

Load `references/pbo-hypothesis-testing.md` whenever proposing threshold or strategy changes (implements Bailey, Borwein, López de Prado, and Zhu 2015 PBO/CSCV discipline).

1. Assign each confirmed defect a stable Fix ID (`FIX-YYYYMMDD-NN`) with linked call IDs, first failed gate, exact one-line correction/code/process change, regression test (today's case), and valid neighboring case that must still pass. Treat draft PRs or live rule edits as separate items requiring explicit owner approval.
2. Track fix lifecycle: `proposed` → `approved` → `active` → `verified` / `regressed`. On each session, grade every active fix as `held`, `recurred`, `version unverified`, or `no qualifying opportunity`.
3. Treat any threshold/strategy tweak as a **hypothesis** with pre-registered baseline, single proposed change, comparison sample, after-cost metrics, reserved out-of-sample sessions, variant count (to control Probability of Backtest Overfitting), and forward shadow run before promotion.

## Step 6: Save & Deliver the Short Executive Report

1. Use `templates/daily-audit-template.md` to write one idempotent daily file to `audits/YYYY-MM-DD.md` (keyed by session, assistant, and decision/message ID so reruns never duplicate records; append dated reconciliations for later updates). If storage is unavailable, return the record inline marked `unsaved`.
2. Update `audits/fixes_register.json` and `audits/scorecard.json` (rolling 20-session view of `Right`/`Wrong`, gradable count, all other outcomes/unknowns, rule-fail rates, coverage, delay, missed setups, fill/unpriced rates, and after-cost metrics grouped by setup, ticker, timeframe, and time-of-day; withhold best/worst rankings on thin samples).
3. Start the user-facing short report with:
   - Counts by outcome, confirmed rule failures, data coverage, and realized broker P&L status
   - Top 3 highest-impact findings in **`said → happened → evidence → fix`** format (each linked to call ID + source + timestamp)
   - Up to 2 missed setups
   - Numbered fixes awaiting owner approval
   - Recurrence check on active fixes
   - One approved rule to emphasize next session
