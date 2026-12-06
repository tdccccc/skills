---
name: deep-swarm
description: >-
  Orchestrate ledger-driven, depth-first multi-agent Swarms with two-tier independent
  verification (Repeat-Audit + adversarial Sceptic), holdout/blindness locks, global
  Scout reconnaissance, and persistent Backlog/Handover memory. Use this skill when
  running complex scientific/ML research campaigns, multi-stage AI coding refactors,
  performance/reliability engineering, or any autonomous multi-agent workflow where
  rigorous falsification, zero-leakage verification, and anti-thrashing discipline matter.
---

# Deep-Swarm Orchestration Protocol

A domain-agnostic, ledger-driven multi-agent orchestration framework combining **strong coordinator resource governance** with **decentralized scientific immunity** (`Repeat-Audit`, adversarial `Sceptic`, global `Scout`, `STALE` dependency tracking, and depth-first anti-thrashing).

> **Swarm Tool Constraint**: Only invoke native `/swarm` worker management when the user explicitly started `/swarm` or a swarm is already active; otherwise implement the same roles via `invoke_subagent` (passing isolated `Workspace: "share"` for authors and `"inherit"` for read-only verifiers/scouts).

---

## 1. Domain Profiles (Pick One at Project Bootstrap)

Map the universal skeleton onto the active project before spawning workers:

| Universal Concept | Profile A: Scientific / ML Research | Profile B: AI Coding / Systems Engineering |
|---|---|---|
| **Work Unit** | `experiments/expXX_<name>/` | `workstreams/wsXX_<name>/` or PR/RFC slice |
| **Depth Hierarchy (`L4 > L3 > L2 > L1`)** | `L4_raw_modality` (images/spectra) > `L3_raw_signal` (cutouts/events) > `L2_features_model` > `L1_posthoc_stacking` | `L4_architecture_root_cause` > `L3_core_dataflow_algo` > `L2_module_logic` > `L1_surface_patch` |
| **Locked Eval Set (Blindness Lock)** | `test_strict` / blind holdout | Independent benchmark suite / prod shadow traffic |
| **Tier-1 `Repeat-Auditor`** | Zero-code-reuse numerical reproduction + anti-leakage audit | Independent test/repro harness + security/invariant review |
| **Tier-2 `Sceptic` (Red Team)** | Alternative physics/priors/cuts/subsamples trying to break claims `> 2σ` | Fuzzing, fault injection, concurrency stress, counterexamples trying to break invariants |
| **Global `Scout`** | Error-budget & systematic-bias bottleneck scan | Profiling, coupling hotspot & technical-debt bottleneck scan |
| **Ledger Files** | `REGISTRY.md`, `BACKLOG.md`, `metrics.json` | `ARCHITECTURE_LEDGER.md`, `BACKLOG.md`, `verdict.json` |

---

## 2. Core Architecture (1 Coordinator + 5 Dynamic Roles)

### Coordinator (Human PI + Main Agent)
Owns **three non-delegable responsibilities**:
1. **Hard Guardrails & Scope**: Enforce blindness/eval locks, zero-leakage/safety invariants, and stop-loss budgets.
2. **Compute & Workspace Arbitration**: Hold the single heavy-compute token (at most **1** heavy GPU/build/load worker at a time; run read-only `Repeat-Auditor`, `Scout`, and `Synthesiser` in parallel). Give code authors isolated `workspace:"share"`; keep readers/verifiers on `workspace:"inherit"`.
3. **Ledger Hygiene & Merge Gate**: Merge and commit changes **only** after required audit gates pass; escalate to the human PI at hard gates (baseline promotion, `DISPUTED` core claims, blind-eval unlock, or budget exhaustion).

### The 5 Task Roles
Full copy-paste briefing templates live in [references/role_prompts.md](./references/role_prompts.md).
1. **`Explorer`** *(write, isolated workspace)*: Executes deep, staged work from the highest-leverage `Idea` or `Stuck` breakthrough; strictly respects the Blindness Lock during iterative search; writes `HANDOVER.md` on multi-stage or interrupted runs.
2. **`Repeat-Auditor`** *(read-only, zero code reuse)*: Independently re-implements verification/evaluation from scratch (zero imports from the author's script), checks leakage/invariant violations line-by-line, and verifies `headline_claims` (`PASS` / `PASS-WITH-CAVEAT` / `FAIL`).
3. **`Sceptic`** *(adversarial red team)*: Attacks **already-`PASS`ed** milestone claims using genuinely different models, slices, edge cases, or assumptions—trying to break them (`SURVIVED` vs `DISPUTED`). Split strictly into:
   - **`val-Sceptic`** (during autonomous exploration: strictly `val`/dev-only, feeds back into pruning/redesign).
   - **`release-Sceptic`** (before milestone promotion or publication: may inspect unlocked holdout/test data to issue `SURVIVED`/`DISPUTED`, **never** used to hill-climb the same candidate).
4. **`Scout`** *(read-only global reconnaissance)*: Reads the entire ledger, backlog, docs/paper, and error/latency budget with zero sunk cost to identify the **largest and shallowest bottleneck**, flag diminishing-returns thrashing, and re-rank `Open Ideas`.
5. **`Synthesiser`** *(integration & docs)*: Updates main baseline/trunk, ledger tables, figures/benchmarks, and living docs once upstream claims are `PASS` + `SURVIVED` (or when downstream synthesis goes `STALE`), explicitly listing `depends_on` and `not_used` omissions.
   - **Synthesis / Deliverable Red-Team Gate**: Before finalizing any major synthesis deliverable (paper PDF + figures, dashboard HTML, public API/docs release), run a lightweight read-only **Deliverable Red-Team Audit** checking visual/layout integrity, math-vs-code/table consistency, zero build warnings, and zero forbidden code/internal leakage.

---

## 3. Shared Ledger Contract & State Machine

Templates live in [references/ledger_templates.md](./references/ledger_templates.md).

1. **Structured Result Metadata** (`metrics.json` or `verdict.json`):
   - `meta`: `id`, `depth_level` (`L1`–`L4`), `depends_on` (`["exp05@3b6baa3"]`, pinned to code/metrics commits; doc-only edits do not trigger `STALE`), `supersedes`, `blind_eval_status` (`val_only` | `blind_unlocked`), and optional terminal `lifecycle_status` (`active` | `verified_baseline` | `closed_stoploss` | `archived`).
   - `headline_claims`: Core contract values that `Repeat-Auditor` MUST match.
   - `diagnostics`: Auxiliary/supporting variants (`supporting: true` equivalent) that inform readers without blocking verification.
2. **Audit / Sceptic / Scout Report Header** (machine-parseable top lines):
   ```markdown
   - **Role**: `repeat-auditor` | `val-sceptic` | `release-sceptic` | `scout`
   - **Targets**: `exp05`, `exp06`
   - **Verdict**: `PASS` | `PASS-WITH-CAVEAT` | `FAIL` | `SURVIVED` | `PARTIAL_DISPUTED` | `DISPUTED` | `ADVISORY`
   ```
3. **Shared `BACKLOG.md` (4 Living Sections)**:
   - `Observations`: Anomalies, edge cases, caveats noticed mid-run (no new model/PR required).
   - `Open Ideas`: Actionable hypotheses with `from`, `target_level`, priority, and **discriminating outcomes** (what result A vs result B proves).
   - `Stuck Puzzles`: Stubborn bottlenecks with prior attempts, quantitative evidence, downstream `rests_on_it`, and entry condition (no retries without genuinely new data, mechanism, or discriminating test).
   - `Dead Ends`: Falsified routes + quantitative evidence + sole restart condition (prevents cross-session amnesia).
   - **Anti-Bloat Archival**: Move `DONE`/`RESOLVED` items older than 2 waves into `BACKLOG_ARCHIVE.md` once > 10 resolved rows accumulate; always retain `Dead Ends` and open `Stuck` items.

4. **Lifecycle State Machine**:
   ```text
   IN_PROGRESS (val-only) ──► UNCHECKED ──(Repeat-Auditor)──► REPEATED_PASS
                                   │ FAIL                           │
                                   ▼                                │ (Milestones / Promotions)
                             fix or DEAD_END                        ▼
                                                           (Sceptic Red Team)
                                                          ╱                  ╲
                                               SURVIVED ◄┘                    └► DISPUTED (→ Stuck / P0 Idea)
                                                   │
                                        (Blind Unlock / Merge)
                                                   ▼
                                           VERIFIED_HEADLINE ──(upstream commit moves)──► STALE (→ Synthesiser)
   ```

---

## 4. The Orchestration Loop (Step-by-Step)

Run this loop for each wave or autonomous sprint:

1. **Inspect Ledger & `NEEDS`**:
   Run the bundled read-only checker against the project root:
   ```bash
   python3 ~/.gemini/config/skills/deep-swarm/scripts/check_ledger.py \
     --root <project_root> --work-dir <experiments_or_workstreams_dir>
   ```
   Review `SHORT` (audit debt, `STALE` downstream), `WANTED` (`Sceptic` debt, `Scout` due, shallow-depth thrashing alert), and `OPEN` (`P0` ideas, `Stuck`).
2. **Pay Verification Debt First (Backpressure)**:
   - Any `UNCHECKED` completed unit MUST get a `Repeat-Auditor` before its results enter a baseline, synthesis, or downstream dependency.
   - Any `STALE` synthesis/doc whose `depends_on` upstream changed MUST be flagged for `Synthesiser`.
3. **Depth-First Exploration & Anti-Thrashing**:
   - Reject `L1/L2` micro-tweaks once diminishing returns fall below the project's minimum effect size gate; redirect compute to the largest/shallowest error or latency bottleneck (`L4 > L3 > L2 > L1`).
   - Break deep `L3/L4` work into independently verifiable **Stages** (e.g., Stage 1 data/pipeline null-tests → Stage 2 pilot → Stage 3 full integration) with a `HANDOVER.md` at each checkpoint.
   - **Stop-Loss**: Mark an idea `Dead End` after **2** failed `val`/dev iterations without meaningful gain; mark `Stuck` after **3** identical debugging failures.
4. **Mandatory 3-Question Wrap-Up Spillover**:
   Before any `Explorer`, `Repeat-Auditor`, or `Sceptic` closes its turn, it MUST ask:
   1. *What is the single highest-leverage next test if we had another week?*
   2. *What concrete test could falsify what we just concluded?*
   3. *Did we spot any unexplained anomaly, caveat, or dead end worth preserving?*
   Append **only high-signal items** to `BACKLOG.md` (*post none rather than weak filler*).
5. **Two-Stage Wave Transition (`Sceptic` → `Scout`, Avoiding Race Conditions)**:
   At every major wave or milestone boundary:
   - **Phase A**: Run **`Sceptic`** first (alone or while `Scout` only audits code/doc gaps) so `SURVIVED` vs `DISPUTED` verdicts are finalized.
   - **Phase B**: Run **`Scout`** (or finalize `Scout`'s ranking) **with `Sceptic`'s `DISPUTED` findings in hand**, producing an updated error/bottleneck budget and ranked next-wave plan.
   - **Human PI Checkpoint**: Present the `Sceptic` scorecard + `Scout` top-3 ranking to the user before unlocking blind holdout evaluation, promoting a new main baseline, or starting the next major wave.

---

## 5. Blindness Lock & Bounded-Autonomy Rules

When the user asks for an **autonomous sprint** (e.g., paired with `/swarm` and `/goal`):
1. **Strict Holdout Lock & Inference-Time Observability**:
   - `Explorer`, `Scout`, and `val-Sceptic` operate **exclusively on `train/val` (or dev/staging)**. Never iteratively select ideas across rounds based on repeated holdout/blind-test peeking (prevents adaptive overfitting).
   - **Inference-Time Feature Observability Guardrail**: When `Sceptic` discovers a stratified bias/coverage gap and proposes a conditional fix (e.g., 2D Mondrian calibration), verify that every conditioning variable is strictly observable at deployment/inference time—never introduce eval-only labels (such as probe/survey membership or ground-truth strata) into pure inference pipelines.
2. **Explicit Hard Caps**: Confirm or set at sprint start:
   - Max work units / iterations (e.g., `<= 3` experiments per sprint)
   - Heavy-compute concurrency (`1` heavy GPU/build job + `N` read-only jobs)
   - Minimum effect size threshold (e.g., expected gain `>= 0.005` target metric or resolving a `DISPUTED` systematic)
3. **Mandatory Escalation Triggers (Stop & Report to User)**:
   - A core baseline or paper/production claim is marked `DISPUTED`;
   - A `val`-validated candidate is ready to request **one-shot blind holdout unlock**;
   - A new external multi-GB data download, breaking public API change, or global config mutation is required;
   - Budget/iteration cap is reached.

---

## 6. Validation Checklist (Verify Skill Setup in a Project)

After bootstrapping a project with this skill:
- [ ] `BACKLOG.md` exists with all 4 sections (`Observations`, `Open Ideas`, `Stuck Puzzles`, `Dead Ends`).
- [ ] `check_ledger.py` exits `0` and accurately lists work units, audit counts, `STALE` status, and `NEEDS`.
- [ ] Role prompts in [references/role_prompts.md](./references/role_prompts.md) are customized with the project's exact Blindness Lock paths and effect-size thresholds.
- [ ] At least one `Repeat-Auditor` and one `Sceptic` report follow the standard 3-line metadata header (`Role`, `Targets`, `Verdict`).
