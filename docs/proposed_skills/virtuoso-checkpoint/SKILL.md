---
name: virtuoso-checkpoint
description: "Draft (unactivated): Produce canonical evidence-backed CHECKPOINT.md and reversible patch deliverables at each Virtuoso roadmap stop gate."
---

# virtuoso-checkpoint (Proposed Draft — Not Activated)

## Purpose
Preserve verifiable continuity across sessions and enforce roadmap stop gates without advancing past approved scope.

## Required Checkpoint Sections
1. **Status Verdict:** Report explicit `PASS`, `FAIL`, `PARTIAL`, or `BLOCKED` per phase.
2. **Exact Git & Environment Identity:** Repo URL, untouched `main` SHA, local branch name, exact local commit SHA(s), patch artifact path, Python/uv versions, and pinned lockfile.
3. **Commands & Actual Results:** Exact commands executed, exit codes, pass/fail counts, timing, and before/after comparisons (never summarized from memory or fabricated).
4. **Authority & Data-Access Attestation:** Confirm zero live brokerage orders, zero unapproved remote writes, zero sensitive data in output, and exact connector/skill posture.
5. **Rollback Plan:** Exact copy-pasteable `git` commands to inspect, discard, or revert the local branch without touching `main`.
6. **Next Phase Proposal:** Scope, deliverables, estimated effort/cost, and explicit blockers/approvals required before starting the next phase—then STOP.
