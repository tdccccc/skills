# Deep-Swarm Ledger & Artifact Templates

---

## 1. `metrics.json` / `verdict.json` Standard Schema

```json
{
  "meta": {
    "id": "exp07_stage2_joint_wl",
    "depth_level": "L3_raw_signal",
    "depends_on": [
      "exp04@cf5981d",
      "exp05@3b6baa3"
    ],
    "supersedes": "exp06",
    "blind_eval_status": "val_only",
    "lifecycle_status": "active",
    "concepts_used": [
      "mondrian_calibration"
    ],
    "not_used": [
      {"id": "exp03", "reason": "GBDT v3 excluded from differentiable Stage-2 backbone; fused downstream only if needed."}
    ]
  },
  "headline_claims": {
    "primary_metric": {"value": 0.085, "sigma": 0.011, "split": "val"},
    "low_mass_bias": {"value": 0.94, "sigma": 0.07, "split": "val"}
  },
  "diagnostics": {
    "ablation_no_cov_scaling": {"value": 0.89, "supporting": true},
    "runtime_sec": 4200
  }
}
```

Valid `depth_level` tags (ranked deepest to shallowest):
- `L4_raw_modality` / `L4_image` / `L4_architecture_root_cause` (rank 4)
- `L3_raw_signal` / `L3_raw_cutout_shear` / `L3_core_dataflow_algo` (rank 3)
- `L2_features_model` / `L2_cached_feat` / `L2_module_logic` (rank 2)
- `L1_posthoc_stacking` / `L1_surface_patch` (rank 1)

---

## 2. `BACKLOG.md` Template

```markdown
# Project Research / Engineering Backlog

> Shared cross-session discovery pool governed by `deep-swarm`.
> - **3-Question Wrap-Up**: Before closing any work unit or audit, ask: (1) highest-leverage next test? (2) what could falsify this claim? (3) any anomaly or dead end? Post none rather than weak filler.
> - **Depth-First**: Prefer L4 > L3 > L2 > L1 bottleneck work over shallow micro-tweaks.
> - **Blindness Lock**: Iterative exploration stays strictly `val`/dev-only until unlocked.
> - **Archival Hygiene**: Move `DONE`/`RESOLVED` items older than 2 waves to `BACKLOG_ARCHIVE.md` once >10 resolved rows accumulate; keep `Dead Ends` and open `Stuck` items visible.

## 1. Observations
| ID | Source | Depth | Quantitative Evidence / Repro Pointer | Status |
|---|---|---|---|---|
| **OBS-01** | `exp01` | `L3_raw_signal` | Concrete anomaly + exact file/line + magnitude | `OPEN` |

## 2. Open Ideas
| ID | Role | From | Target Depth | Priority | Hypothesis, Concrete Plan & Discriminating Outcomes | Status |
|---|---|---|---|---|---|---|
| **IDEA-01** | `Explorer` | `OBS-01` | `L3_raw_signal` | **P0** | Plan + what outcome A vs outcome B proves + stop-loss | `OPEN` |

## 3. Stuck Puzzles
| ID | Bottleneck Description | Prior Attempts & Measured Values | Downstream `rests_on_it` | Entry Condition (New Data/Mechanism/Test Required) |
|---|---|---|---|---|
| **STUCK-01** | Persistent bottleneck | 1. Attempt A -> result; 2. Attempt B -> result | Affected claims/modules | Do not retry without genuinely new X |

## 4. Dead Ends
| ID | Abandoned Route | Source | Falsifying Evidence & Root Cause | Sole Restart Condition |
|---|---|---|---|---|
| **DEAD-END-01** | Falsified approach | `exp04` | Exact failure metric + root cause | Only revisit if invariant Y changes |
```

---

## 3. `HANDOVER.md` Template (Mandatory for Multi-Stage or Interrupted Long Runs)

```markdown
# Handover: <work_unit_id>

- **Updated**: `<YYYY-MM-DD HH:MM>`
- **Stage Reached**: Stage 1 of 3 (`COMPLETE` / `PARTIAL`)
- **Blindness Lock State**: `val_only`

## Completed & Verified Artifacts
- Script: `<path>`
- Cached outputs: `<path>` (size, row count, sanity checks passed)

## Dead Ends Already Ruled Out (Do Not Repeat)
- `<approach>` failed because `<evidence>`

## Exact Next Step for Incoming Worker
1. Load `<artifact>` and run `<command>`.
2. Success gate on `val`: `<quantitative criterion>`.
3. Stop-loss: if `<condition>`, mark `DEAD_END` and exit.
```

---

## 4. Machine-Parseable Audit / Sceptic / Scout Header

Place these 3 lines in the top 30 lines of every audit, sceptic, or scout markdown report so `check_ledger.py` automatically links targets and verdicts regardless of filename:

```markdown
- **Role**: `repeat-auditor` | `val-sceptic` | `release-sceptic` | `scout`
- **Targets**: `exp05`, `exp06`
- **Verdict**: `PASS` | `PASS-WITH-CAVEAT` | `FAIL` | `SURVIVED` | `PARTIAL_DISPUTED` | `DISPUTED` | `ADVISORY`
```

Every `Sceptic` report (`val-sceptic` or `release-sceptic`) must also include a non-empty falsification boundary section anywhere in the document:

```markdown
## Falsification Boundary
- **What would flip this verdict to `DISPUTED`**: Concrete stress test, distribution shift, or edge regime where the claim breaks (e.g., high-noise tail `SNR < 5` or >10x concurrent write bursts).
```

---

## 5. `CONCEPTS.md` Template (Plain-Language Method Registry — Gate 2)

Every non-trivial algorithm, statistical technique, or architectural mechanism introduced by the Swarm must be registered here **before** burning heavy compute or promoting to baseline:

```markdown
# Project Concept & Method Registry

> Governed by `deep-swarm` Complexity Gate. Replace or remove the example rows below when bootstrapping a new project. No `PENDING_PI` or unlisted concept may be used by a living unit or enter a promoted baseline.

| Concept ID | Plain-Language Intuition (No Jargon) | Pain Point Solved | Why Not Simpler? | Failure Mode / Assumptions | Status |
|---|---|---|---|---|---|
| `mondrian_calibration` | Split predictions into observable buckets (like brightness bins) and calibrate error bars inside each bucket separately, instead of using one global average | Global calibration looked fine overall but severely under-covered faint/low-mass regimes (`OBS-03`) | Single global temperature scaling cannot fix heteroscedastic bias across observable strata | Breaks if bucket sample counts are too small (<50) or if conditioning uses non-observable eval labels | `PI_APPROVED` |
| `sinkhorn_alignment` | Smoothly match two distributions by solving a regularized optimal-transport matrix instead of hard nearest-neighbor matching | Feature drift between wave-1 and wave-2 sensors (`STUCK-02`) | Mean/variance whitening failed to align multimodal tails (`exp04`) | Sensitive to entropy regularization `eps`; degrades if class priors shift sharply | `PENDING_PI` |
```

---

## 6. `PI_BRIEF_waveXX.md` Template (Immutable Per-Wave Executive Digest — Gate 1 & Gate 3)

Create a **new immutable file per wave** (`PI_BRIEF_wave01.md`, `PI_BRIEF_wave02.md`, ...) so historical `Reviewed Units` and `Promotions / Unlocks Approved` sign-offs are preserved across waves. Place the 4-line sign-off header in the top 30 lines so `check_ledger.py` automatically verifies Pace Gate and Promotion Gate compliance:

```markdown
# PI Wave Brief: Wave 02

- **Wave**: `wave02`
- **Reviewed Units**: `exp05`, `exp06`, `exp07`
- **Promotions / Unlocks Approved**: `exp07`
- **PI Sign-off**: `PENDING_PI`

> Sign-off values: `PENDING_PI` (awaiting 5-minute PI review meeting) | `APPROVED` (next wave & listed promotions authorized) | `HOLD` (paused for deeper clarification) | `REDIRECT` (units reviewed; next wave redirected per PI notes below).

## 1. What Changed in Our Understanding (<= 5 Plain Sentences)
- Mainline moved from `exp04` to `exp07`: fixing dataflow bottleneck X cut error by 18% on `val`.
- `exp06` was superseded by `exp07`; `exp05` hit stop-loss and is dead (you do not need to read `exp05` or `exp06`).

## 2. Mainline Lineage (What Lives vs. What You Can Skip)
- **Living Mainline**: `exp01 -> exp04 -> exp07` (`REPEATED_PASS`, `val-Sceptic SURVIVED`)
- **Superseded (skip)**: `exp06` (by `exp07`)
- **Dead / Stop-loss (skip)**: `exp05` (no gain after 2 `val` tries)

## 3. New Concepts Introduced (Summary & `CONCEPTS.md` Links)
- `mondrian_calibration` (`PI_APPROVED` in `CONCEPTS.md`): <1-sentence intuition + failure boundary; full 4-line primer in `CONCEPTS.md`>

## 4. Key Forks, Rejected Simpler Alternatives & Sceptic Counterfactuals (<= 3)
1. **Why `exp07` over simpler `exp06`**: `exp06` leaked variance in the tail; removing module M degrades low-mass bias from 0.94 to 0.81.
2. **Sharpest Red-Team Boundary (`val-Sceptic`)**: `exp07` survived 3 perturbations, **but would flip to `DISPUTED` if** bucket sample size drops below 50 or sensor noise increases >2x.

## 5. Decisions Needed from PI (A/B/C Menu)
- **Decision 1 (Promotion)**: Approve `exp07` for one-shot blind holdout unlock? (`A: Approve` / `B: Hold & run ablation without module M` / `C: Reject`)
- **Decision 2 (Next Wave)**: Choose next bottleneck (`A: L4 raw modality IDEA-04` / `B: Resolve STUCK-02 with new data` / `C: Stop & synthesize`)

## 6. PI Notes & Constraints Recorded During Review
- *(Filled during the 5-minute PI Review Meeting before switching `PI Sign-off` to `APPROVED` or `REDIRECT`.)*
```

---

## 7. Optional Physical Gate: `.git/hooks/pre-commit` & CI Templates

- **For every commit (`.git/hooks/pre-commit`)**: use `--strict-promotion-gates` so Git physically blocks unauthorized `verified_baseline` / `blind_unlocked` promotions, living units using unapproved `concepts_used`, and corrupt `metrics.json` — **without** deadlocking normal intermediate commits (new `UNCHECKED` Explorer runs, draft `PENDING_PI` concept cards, or draft `PI_BRIEF_waveXX.md` files).
- **For CI / wave-closure / merge-to-main**: run `check_ledger.py --strict-gates` to enforce ALL `SHORT` debts (including `repeat-auditor`, `STALE`, `falsification-boundary`, and `pace-gate`).

```bash
#!/usr/bin/env bash
set -euo pipefail

# Set DEEP_SWARM_CHECKER or let the hook locate common skill install paths.
# Pass --work-dir <dir> if your project does not use experiments/ or workstreams/.
CHECKER="${DEEP_SWARM_CHECKER:-}"
if [ -z "$CHECKER" ]; then
  for p in \
    "$HOME/.claude/skills/deep-swarm/scripts/check_ledger.py" \
    "$HOME/.gemini/config/skills/deep-swarm/scripts/check_ledger.py" \
    "$HOME/.agents/skills/deep-swarm/scripts/check_ledger.py" \
    "$HOME/.zcode/skills/deep-swarm/scripts/check_ledger.py"; do
    if [ -f "$p" ]; then
      CHECKER="$p"
      break
    fi
  done
fi

if [ -z "$CHECKER" ] || [ ! -f "$CHECKER" ]; then
  echo "ERROR: deep-swarm check_ledger.py not found. Set DEEP_SWARM_CHECKER to enable pre-commit gate." >&2
  exit 1
fi

python3 "$CHECKER" --root "$(git rev-parse --show-toplevel)" --strict-promotion-gates
```
