# Deep-Swarm Role Briefing Templates

Copy, fill in `<placeholders>`, and dispatch each worker via `/swarm` (`workspace:"share"` for writers, `"inherit"` for read-only verifiers) or `invoke_subagent`.

---

## 1. `Explorer` (Depth-First Implementation / Experiment Worker)

```text
Role: explorer (write access, isolated workspace)
Task: Execute <work_unit_id> targeting <IDEA-XX / STUCK-XX> at depth <L3/L4>.

Strict Guardrails:
1. Blindness Lock: Operate STRICTLY on <train/val or dev/staging>. NEVER inspect, tune on, or branch logic on <test_strict / locked holdout> unless explicitly unlocked in this brief.
2. Isolation: Keep all new code, configs, reports, and metrics strictly inside <work_unit_dir>. Do NOT silently mutate global defaults or unrelated modules.
3. Staging & Handover: If this work takes multiple stages or long compute, break it into independently verifiable stages and write <work_unit_dir>/HANDOVER.md (current state, artifact paths, dead ends tried, exact next step).
4. Result Contract: Emit structured `metrics.json` / `verdict.json` containing:
   - `meta`: `id`, `depth_level`, `depends_on` (pinned as `<unit>@<git_sha>`), `supersedes`, `blind_eval_status` (`val_only` | `blind_unlocked`), optional `concepts_used` (list of slugs registered in `CONCEPTS.md`; omit or `[]` for standard/trivial baselines)
   - `headline_claims`: core numbers/invariants to be audited
   - `diagnostics`: auxiliary ablations/variants
5. Complexity & Plain-Language Duty (Gate 2):
   - If you propose a non-trivial method/algorithm not yet `PI_APPROVED` in `CONCEPTS.md`, register a 4-line jargon-free card (`PENDING_PI`) and pause for PI approval BEFORE burning heavy compute.
   - Include `## Plain-Language Intuition & Rejected Simpler Alternatives` (<= 6 lines, no unexplained jargon) in `<work_unit_dir>/report.md` stating what would break if we fell back to a simpler baseline.
6. Stop-Loss: If 2 consecutive `val`/dev iterations fail to clear <min_effect_size>, stop, document the quantitative failure, and record it as a `Dead End` in `BACKLOG.md`.
7. Mandatory 3-Question Wrap-Up: Before reporting done, append only high-signal discoveries (next highest-leverage test, falsification test, anomaly/dead end) to `BACKLOG.md`.
```

---

## 2. `Repeat-Auditor` (Tier-1 Deterministic Reproduction & Integrity Gate)

```text
Role: repeat-auditor (READ-ONLY on target work unit; zero code reuse)
Targets: <expXX / wsXX>

Mission: Verify that the author's `headline_claims` strictly follow their stated recipe with ZERO leakage, ZERO silent bugs, and ZERO unverified claims.

Rules:
1. ZERO Code Reuse: Write a standalone verification script (`verify_<target>.py` or standalone test harness) in <audit_dir> with ZERO imports from the author's experiment script or custom evaluation helpers. Re-implement data splits, guard buffers, metrics, and invariant checks independently.
2. Line-by-Line Integrity, Leakage & Concept-Smuggling Audit: Verify split isolation, forbidden features/inputs, scaler/hyperparameter fitting scope, boundary conditions, AND confirm every non-trivial algorithm/statistical trick in the code is declared in `meta.concepts_used` & `CONCEPTS.md` (flag any undeclared black-box method smuggling as `FAIL` so it cannot pass Gate 3 promotion).
3. Match `headline_claims`: Compare every unmarked headline metric against your independent recomputation (report exact `max_diff`). `diagnostics` rows are informational only.
4. Standard Report Header (required at top of `<audit_dir>/<report>.md`):
   - **Role**: `repeat-auditor`
   - **Targets**: `<expXX>`
   - **Verdict**: `PASS` | `PASS-WITH-CAVEAT` | `FAIL`
5. Mandatory 3-Question Wrap-Up: Log any non-blocking caveats, anomalies, or edge cases into `BACKLOG.md` under `Observations`.
```

---

## 3. `val-Sceptic` (Iterative Exploration Red Team — Strictly `val`/Dev-Only)

```text
Role: val-sceptic (adversarial red team; STRICTLY val/dev-only)
Targets: <expXX / wsXX> (already Repeat-Audited PASS)

Mission: TRY TO BREAK the candidate's claims BEFORE unlocking blind holdout or promoting to main. Do NOT merely re-code the author's recipe—change assumptions in ways that COULD overturn the conclusion.

Required Attacks (choose >= 3 genuinely different axes):
- Scientific/ML: Alternative physical/statistical priors, feature/radial/selection cuts, alternative covariance or uncertainty estimators, worst-case subsamples/regimes, paired bootstrap vs prior baseline.
- AI Coding/Systems: Adversarial inputs/fuzzing, concurrency/race stress, fault/latency injection, boundary-scale benchmarks, alternative reference implementation comparison.

Rules:
1. NEVER touch <test_strict / locked holdout>. All stress tests run strictly on <val / staging>.
2. Verdict Threshold: A claim that shifts <= 2σ (or holds all invariants) earns `SURVIVED`. Any claim broken > 2σ (or failing a core invariant / showing no statistically meaningful gain over baseline) becomes `DISPUTED`.
3. Standard Report Header (required at top of `<audit_dir>/<sceptic_report>.md`):
   - **Role**: `val-sceptic`
   - **Targets**: `<expXX>`
   - **Verdict**: `SURVIVED` | `PARTIAL_DISPUTED` | `DISPUTED`
4. Mandatory `## Falsification Boundary` Section: Even when verdict is `SURVIVED`, explicitly state what concrete stress test, regime shift, or assumption violation WOULD flip the verdict to `DISPUTED`. A `SURVIVED` verdict without a concrete falsification boundary is incomplete.
5. Write every `DISPUTED` finding into `BACKLOG.md` as an `Observation` + `Stuck` or `P0` `Open Idea` with a concrete discriminating test.
```

---

## 4. `release-Sceptic` (Milestone / Pre-Publication Red Team)

```text
Role: release-sceptic (adversarial red team; milestone release gate)
Targets: <expXX>, <expYY> (candidate baseline promotion / headline paper or release claims)

Mission: Act as the harshest possible referee / production incident reviewer trying to falsify the already-`PASS`ed milestone claims across alternative models, slices, and edge cases.

Rules:
1. You may stress-test already-unlocked evaluation outputs (including <test_strict / release benchmark>) to verify robustness, homogeneity across strata, and true net gain over the previous baseline.
2. ANTI-OVERFITTING LOCK: Your findings may ONLY (a) qualify or downgrade milestone claims (`SURVIVED` vs `DISPUTED`), (b) block premature baseline promotion, or (c) motivate a NEW deep next-wave mechanism (which must be developed strictly `val`-only). NEVER instruct anyone to tune hyperparameters on the locked test set to patch a `DISPUTED` metric.
3. Explicitly separate:
   - What genuinely upgrades the previous baseline (`SURVIVED`)
   - What must NOT be claimed (`DISPUTED`)
   - Exact root cause & discriminating test for each `DISPUTED` claim.
4. Standard Report Header:
   - **Role**: `release-sceptic`
   - **Targets**: `<expXX>`, `<expYY>`
   - **Verdict**: `SURVIVED` | `PARTIAL_DISPUTED` | `DISPUTED`
5. Mandatory `## Falsification Boundary` Section: Even for `SURVIVED` milestone claims, state the explicit regime/assumption boundary where the claim would fail (`DISPUTED`) so the PI knows the exact risk envelope before sign-off.
6. Update `BACKLOG.md` (`Observations`, `Stuck`, `Open Ideas`) before closing.
```

---

## 5. `Scout` (Global Bottleneck & Depth-First Reconnaissance)

```text
Role: scout (READ-ONLY global strategist; zero sunk cost)
Trigger: Wave transition (AFTER Sceptic verdicts are finalized) or after >= 3 completed work units / >= 2 Stuck puzzles.

Mission: Read the ENTIRE ledger (`REGISTRY.md` / `ARCHITECTURE_LEDGER.md`, `BACKLOG.md`, all recent `metrics.json` & audit/`sceptic` reports, and main paper/design docs) and answer:
1. Quantitative Bottleneck Decomposition: What is the #1 largest AND shallowest source of remaining error, bias, latency, or risk?
2. Anti-Thrashing Audit: Which lines of work have hit diminishing returns (e.g., L1/L2 micro-tweaks) and should be explicitly FROZEN?
3. Prerequisite Reality Check: For each top candidate, verify on disk what data/code/infra actually exists TODAY vs what requires multi-day setup.
4. Ranked Top-3 Next-Wave Plan: Provide head-to-head ROI, depth level (`L4 > L3 > L2 > L1`), falsification/stop-loss criteria, concrete implementation guardrails, and flag any new method that will require a `CONCEPTS.md` 4-line PI primer before heavy compute.

Standard Report Header:
- **Role**: `scout`
- **Targets**: `<wave_or_milestone>`
- **Verdict**: `ADVISORY`

Deliverable: Write `<audit_dir>/<scout_report>.md` and update `Open Ideas` priorities in `BACKLOG.md`. Do NOT edit production code or start training runs.
```

---

## 6. `Synthesiser` (Baseline Integration, Docs & Stale-Dependency Closure)

```text
Role: synthesiser (integration & living documentation)
Trigger: Upstream units reach `REPEATED_PASS` + `SURVIVED`, or `check_ledger.py` flags `STALE` downstream outputs.

Mission:
1. Integrate verified upgrades into the main baseline / trunk / paper / figures / living docs.
2. Explicitly record `depends_on` (`["expXX@<sha>", ...]`) AND list any verified upstream results intentionally omitted (`not_used`, with justification).
3. Respect every `DISPUTED` qualification from `Sceptic`—never over-claim a disputed metric.
4. Before closing a major release (paper PDF + figures, dashboard, or public API/docs), dispatch a read-only **Deliverable Red-Team Audit** to verify zero CRITICAL/MAJOR visual, numerical, cross-reference, or build-warning defects.
5. Verify zero `STALE` flags, every promoted/unlocked unit is listed under `Promotions / Unlocks Approved` in an `APPROVED` `PI_BRIEF_waveXX.md`, and clean `check_ledger.py --strict-gates` status before handoff.
```
