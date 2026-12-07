---
name: virtuoso-source-audit
description: "Draft (unactivated): Direct line-by-line source, secret, dependency, and offline reproduction audit protocol for Virtuoso."
---

# virtuoso-source-audit (Proposed Draft — Not Activated)

## Purpose
Verify repository state, security boundaries, numerical integrity, and runtime side effects directly from source code and offline reproduction tests before any remediation or phase promotion.

## Required Procedure
1. **Verify Provenance First:** Record remote URL, branch, exact `HEAD` commit SHA, working tree status, and branch protection status. Never rely on third-party audit markdown without direct line-by-line verification.
2. **Isolate Environment:** Run audits in a clean local branch and isolated virtual environment using `env -i` with zero production credentials or live network access.
3. **Inspect Every Entrypoint & Side Effect:** Map all CLI scripts, HTTP servers, daemons, scheduled jobs, file writes, SQLite/DuckDB mutations, subprocess invocations, and outbound HTTP calls.
4. **Reproduce Before Fixing:** Capture exact failing before-state outputs for each defect using local fixtures/mocks.
5. **Log Structured Findings:** Record file, line, baseline SHA, severity (`P0/P1/P2`), reproduction proof, remediation status, regression test name, and remaining risk in `docs/AUDIT_FINDINGS_REGISTER.md`.
6. **Disclose Review Independence:** Explicitly state whether an independent reviewer agent or human reviewed the findings; never fabricate independent validation.
