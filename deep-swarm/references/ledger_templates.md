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

Place these 3 lines in the top 25 lines of every audit, sceptic, or scout markdown report so `check_ledger.py` automatically links targets and verdicts regardless of filename:

```markdown
- **Role**: `repeat-auditor` | `val-sceptic` | `release-sceptic` | `scout`
- **Targets**: `exp05`, `exp06`
- **Verdict**: `PASS` | `PASS-WITH-CAVEAT` | `FAIL` | `SURVIVED` | `PARTIAL_DISPUTED` | `DISPUTED` | `ADVISORY`
```
