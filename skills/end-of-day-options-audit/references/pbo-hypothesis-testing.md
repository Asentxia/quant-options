# Anti-Overfitting Hypothesis Testing (PBO / CSCV)

Grounded in Bailey, Borwein, López de Prado, and Zhu (2015), *"The Probability of Backtest Overfitting"* (`backtest-prob.pdf`), any proposed change to trading thresholds, stop offsets, exit timings, or signal gates MUST be treated as a **falsifiable hypothesis** — never promoted directly off a single painful session (like one premature exit or one stop-out).

## Why Single-Session Tweaks Fail

- **Selection bias under multiple testing:** Testing $N$ parameter variants on the same historical sample and picking the in-sample winner inflates apparent Sharpe/win-rate even when true out-of-sample edge is zero.
- **Probability of Backtest Overfitting ($\text{PBO} = \phi$):** Defined as the probability that the strategy configuration ranked #1 in-sample (IS) delivers **below-median** performance out-of-sample (OOS):
  $$\phi = \mathbb{P}\!\left[\bar{\omega}_c < 0.5\right], \quad \lambda_c = \ln\!\left(\frac{\bar{\omega}_c}{1 - \bar{\omega}_c}\right) < 0$$
  where $\bar{\omega}_c$ is the OOS relative rank of the IS-optimal variant across Combinatorially Symmetric Cross-Validation (CSCV) partitions ($S$ equal time blocks, $\binom{S}{S/2}$ symmetric IS/OOS splits).
- **Rule of thumb:** As variant count $N$ grows relative to independent trading sessions $T$, $\text{PBO}$ climbs rapidly toward $>50\%$. Fewer variants, pre-registered hypotheses, and strict OOS reservation keep $\text{PBO}$ low.

## Mandatory Pre-Registration Template for Strategy/Threshold Hypotheses

Before testing any rule or threshold change from an audit:

1. **Hypothesis ID:** `HYP-YYYYMMDD-NN` (linked to `FIX-YYYYMMDD-NN`).
2. **Baseline:** Exact active rule version & parameters (kept live until explicit owner promotion).
3. **Single Proposed Change:** Change ONE variable/condition only (no bundled multi-parameter sweeps).
4. **Economic Rationale:** Clear microstructure/market reason why the change should generalize (not curve-fitting today's bar).
5. **Point-in-Time Universe & Execution Assumptions:** Fixed watchlist/eligibility criteria, executable-side quotes (ask on entry, bid on exit), configured delay, and explicit commissions/slippage.
6. **Variant Count ($N$):** Record EVERY variant tested (including discarded ones) so selection bias is auditable.
7. **Evaluation Protocol:**
   - **Development / IS sample:** Historical sessions used to inspect the change.
   - **CSCV / PBO check (when $S \ge 8$ sessions and $N \ge 2$):** Partition into $S$ chronological blocks, compute OOS rank $\bar{\omega}_c$ of IS winner across splits; reject promotion if $\text{PBO} > 0.35$ or OOS median degradation is negative after costs.
   - **Reserved OOS holdout:** Later sessions strictly untouched during tuning.
   - **Forward shadow run:** Approved paper/shadow tracking alongside live baseline before proposing promotion.
8. **Acceptance Criteria (After Costs):** Net P&L / expectancy improvement, fill rate, setup coverage, max drawdown, and zero degradation on the valid neighboring regression case.
9. **Thin-Sample Gate:** If gradable sample size $n < 15$ calls (or $< 10$ independent sessions), flag `THIN SAMPLE — DO NOT PROMOTE`, withhold best/worst rankings, and keep the fix in `proposed` or `shadow` state.
