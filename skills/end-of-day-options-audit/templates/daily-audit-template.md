# End-of-Day Options Assistant Self-Audit — {{SESSION_DATE}}

- **Session:** {{SESSION_DATE}} (`America/New_York` official close: {{CLOSE_ET}} | Displayed in `America/Phoenix` MST, UTC retained)
- **Audit Generated:** {{GENERATED_MST}} (`{{GENERATED_UTC}}`)
- **Assistant / Routine Scope:** {{SCOPE_SUMMARY}}
- **Active Ruleset Frozen:** {{RULESET_VERSIONS}}
- **Missing / Undefined Resources:** {{MISSING_RESOURCES}}
- **Broker Reconciliation Status:** {{BROKER_STATUS}}

---

## Executive Short Report (TL;DR)

- **Outcome Counts:** Right: `{{RIGHT}}` | Wrong: `{{WRONG}}` | Too late: `{{TOO_LATE}}` | No trigger: `{{NO_TRIGGER}}` | Not actionable: `{{NOT_ACTIONABLE}}` | Inconclusive/Pending: `{{INCONCLUSIVE}}` (Gradable: `{{GRADABLE}}`)
- **Confirmed Process Failures:** `{{PROCESS_FAILS}}`
- **Data Coverage:** Underlying bars: `{{UNDERLYING_COV}}` | Executable option quotes: `{{OPTION_COV}}` | Routine/daemon uptime: `{{DAEMON_COV}}`
- **Realized Broker P&L:** {{REALIZED_PNL}} *(Modeled/Simulated P&L kept separate: {{MODELED_PNL}})*

### Top 3 Highest-Impact Findings (`said → happened → evidence → fix`)

1. **{{FINDING_1_TITLE}}** *(Call `{{CALL_ID_1}}`, {{TS_1}})*
   - **Said:** {{SAID_1}}
   - **Happened:** {{HAPPENED_1}}
   - **Evidence:** {{EVIDENCE_1}}
   - **Fix:** {{FIX_1}}
2. **{{FINDING_2_TITLE}}** *(Call `{{CALL_ID_2}}`, {{TS_2}})*
   - **Said:** {{SAID_2}}
   - **Happened:** {{HAPPENED_2}}
   - **Evidence:** {{EVIDENCE_2}}
   - **Fix:** {{FIX_2}}
3. **{{FINDING_3_TITLE}}** *(Call `{{CALL_ID_3}}`, {{TS_3}})*
   - **Said:** {{SAID_3}}
   - **Happened:** {{HAPPENED_3}}
   - **Evidence:** {{EVIDENCE_3}}
   - **Fix:** {{FIX_3}}

### Missed Setups (Pre-Recorded Watchlist Only)
- **Eligible Denominator:** {{MISSED_DENOM}}
- {{MISSED_SUMMARY}}

### Numbered Fixes Awaiting Owner Approval
{{NUMBERED_FIXES}}

### Active Fixes Recurrence Check
{{ACTIVE_FIXES_STATUS}}

### One Approved Rule to Emphasize Next Session
- {{NEXT_SESSION_RULE}}

---

## Full Frozen Call & Routine Replay Ledger

| Call ID | Source | Delivered (MST / UTC) | Ticker / Contract | Action & Plan Terms | Underlying Replay | Option Replay | Outcome | Process | First Failure |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
{{CALL_LEDGER_ROWS}}

---

## Rolling 20-Session Scorecard Snapshot
{{SCORECARD_SECTION}}

---

## Dated Reconciliations (Append-Only)
- `{{GENERATED_UTC}}` — Initial post-close audit written.
