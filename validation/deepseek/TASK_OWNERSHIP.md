# TASK OWNERSHIP MATRIX & BOUNDARIES

## Principle of Separation

- **Final Authority**: Cael.
- **Lead Implementation Engineer**: Manus.
  - Owns production architecture, production code modules, packaging, production data contracts, live risk enforcement, and final integration.
  - Operates in its isolated cloud sandbox.
- **Independent Validation Specialist**: DeepSeek.
  - Owns independent mathematical verification, reference calculations, adversarial quantitative & security audits, historical simulation methodology, and test fixtures.
  - Never mutates Manus-owned production files directly.
  - Commits all deliverables, findings, and tests under `validation/deepseek/`.
- **Production Runtime Dependencies**: Neither Manus nor DeepSeek Harness is a runtime dependency of Virtuoso.

---

## Detailed Component Allocation

| Domain / Module | Manus (Implementation Lead) | DeepSeek (Validation Specialist) |
| :--- | :--- | :--- |
| **Core Architecture & Engine** (`engine.py`, `cockpit_server.py`) | Primary implementation, refactoring, and performance optimizations. | Audit for numerical stability, race conditions, edge cases, and design flaws. |
| **Broker Connectivity** (`broker_snaptrade.py`) | Production integration, error handling, live account schema mapping. | Adversarial mock testing, schema boundary fuzzing, rate limit handling verification. |
| **Options Greeks & Volatility Modeling** | Production pricing routines, live surface computation. | Mathematical verification against closed-form analytical solutions, numerical precision audits, zero-DTE edge testing. |
| **Causal Analysis & ML** (`causal_moves.py`, `ai_router.py`) | Model serving, feature pipelines, production prompt wiring. | Verification of leakage (lookahead bias), overfitting checks, stationarity tests, causal validity audits. |
| **Market Microstructure & Order Book Analytics** | Ingestion of Unusual Whales / Moomoo order flow and liquidity metrics. | Microstructure validation (tick-rule, bid-ask bounce, trade sign classification, execution latency models). |
| **Risk Enforcement** (`risk_memory.py`) | Circuit breakers, position limit gating, max drawdown controls. | Adversarial stress testing, margin failure simulations, black swan counterexamples. |
| **Live Execution Authority** | **STRICTLY PROHIBITED**: No live or paper order placement, routing, or settlement endpoints permitted. | Independent confirmation of read-only permissions and credential isolation. |

---

## Collaboration Protocol

1. DeepSeek files defects and architectural recommendations into `FINDINGS.md`.
2. Every finding must include:
   - Severity (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`).
   - Affected files and exact line numbers.
   - Reproducible proof-of-concept / test command.
   - Root cause analysis and mathematical / operational impact.
   - Non-destructive proposed patch / reference implementation in `validation/deepseek/`.
3. Manus reviews, adopts, adapts, or rejects findings in production branches.
4. Neither party performs unilateral force-pushes, rebase clobbers, or remote mutation without approval.
