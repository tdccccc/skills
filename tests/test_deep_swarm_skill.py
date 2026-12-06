from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "deep-swarm"
CHECK_LEDGER_PATH = SKILL_DIR / "scripts" / "check_ledger.py"


def load_check_ledger():
    spec = importlib.util.spec_from_file_location("check_ledger", CHECK_LEDGER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


class DeepSwarmSkillContractTests(unittest.TestCase):
    def test_skill_files_and_portability(self) -> None:
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\nname: deep-swarm\n"))
        self.assertNotIn("~/.gemini/config/skills/deep-swarm", skill_md)
        self.assertIn("<skill-directory>/scripts/check_ledger.py", skill_md)
        self.assertTrue((SKILL_DIR / "references" / "role_prompts.md").is_file())
        self.assertTrue((SKILL_DIR / "references" / "ledger_templates.md").is_file())
        self.assertTrue(CHECK_LEDGER_PATH.is_file())

        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("[deep-swarm](deep-swarm/SKILL.md)", readme)

    def test_parse_report_header_role_and_verdict_edge_cases(self) -> None:
        mod = load_check_ledger()
        unit_re = r"(?:exp|ws)\d{2}"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            # Explicit header role must win over filename keywords
            p1 = tmp_dir / "repeat_audit_after_sceptic_exp05.md"
            p1.write_text(
                "- **Role**: `repeat-auditor`\n"
                "- **Targets**: `exp05`\n"
                "- **Verdict**: `PASS` (0 failures detected)\n",
                encoding="utf-8",
            )
            info1 = mod.parse_report_header(p1, unit_re)
            self.assertEqual(info1["role"], "repeat-auditor")
            self.assertEqual(info1["targets"], ["exp05"])
            self.assertEqual(info1["verdict"], "PASS")

            # Underscore variant + leading FAIL before "passed"
            p2 = tmp_dir / "audit_exp06.md"
            p2.write_text(
                "- **Role**: repeat-auditor\n"
                "- **Targets**: exp06\n"
                "- **Verdict**: PASS_WITH_CAVEAT\n",
                encoding="utf-8",
            )
            info2 = mod.parse_report_header(p2, unit_re)
            self.assertEqual(info2["verdict"], "PASS-WITH-CAVEAT")

            p3 = tmp_dir / "audit_exp07.md"
            p3.write_text(
                "- **Role**: repeat-auditor\n"
                "- **Targets**: exp07\n"
                "- **Verdict**: FAIL (passed 2/5 checks)\n",
                encoding="utf-8",
            )
            info3 = mod.parse_report_header(p3, unit_re)
            self.assertEqual(info3["verdict"], "FAIL")

    def test_end_to_end_git_ledger_checks(self) -> None:
        mod = load_check_ledger()
        unit_re = r"(?:exp|ws)\d{2}"

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init")
            git(repo, "config", "user.email", "test@example.com")
            git(repo, "config", "user.name", "Test User")

            work = repo / "experiments"
            audit = work / "audit"
            audit.mkdir(parents=True)

            # exp00 archived automatically
            (work / "exp00_baseline").mkdir()
            (work / "exp00_baseline" / "README.md").write_text("# baseline\n", encoding="utf-8")

            # exp01 completed unit
            exp01 = work / "exp01_core"
            exp01.mkdir()
            (exp01 / "README.md").write_text("# exp01\n", encoding="utf-8")
            (exp01 / "report.md").write_text("# report\n", encoding="utf-8")
            (exp01 / "metrics.json").write_text(
                json.dumps(
                    {
                        "meta": {
                            "id": "exp01_core",
                            "depth_level": "L3_raw_signal",
                            "blind_eval_status": "val_only",
                        },
                        "headline_claims": {"score": 0.9},
                    }
                ),
                encoding="utf-8",
            )

            # Malformed repeat report (missing verdict) must NOT mark REPEATED_PASS
            (audit / "repeat_exp01_v0.md").write_text(
                "- **Role**: `repeat-auditor`\n- **Targets**: `exp01`\n",
                encoding="utf-8",
            )

            git(repo, "add", ".")
            git(repo, "commit", "-m", "initial")
            exp01_sha = git(repo, "rev-parse", "--short", "HEAD")

            # Add exp02 depending on exp01@exp01_sha + exp03 with corrupt json + exp04 with bad sha
            exp02 = work / "exp02_downstream"
            exp02.mkdir()
            (exp02 / "report.md").write_text("# exp02\n", encoding="utf-8")
            (exp02 / "metrics.json").write_text(
                json.dumps(
                    {
                        "meta": {
                            "id": "exp02_downstream",
                            "depth_level": "L3_raw_signal",
                            "depends_on": [f"exp01@{exp01_sha}"],
                        }
                    }
                ),
                encoding="utf-8",
            )

            exp03 = work / "exp03_corrupt"
            exp03.mkdir()
            (exp03 / "report.md").write_text("# exp03\n", encoding="utf-8")
            (exp03 / "metrics.json").write_text("{broken json", encoding="utf-8")

            exp04 = work / "exp04_bad_pin"
            exp04.mkdir()
            (exp04 / "report.md").write_text("# exp04\n", encoding="utf-8")
            (exp04 / "metrics.json").write_text(
                json.dumps(
                    {
                        "meta": {
                            "id": "exp04_bad_pin",
                            "depends_on": ["exp01@deadbeef0000"],
                        }
                    }
                ),
                encoding="utf-8",
            )

            # Commit an ancient FAIL report for exp01
            (audit / "repeat_exp01_v1.md").write_text(
                "- **Role**: `repeat-auditor`\n- **Targets**: `exp01`\n- **Verdict**: `FAIL`\n",
                encoding="utf-8",
            )
            git(repo, "add", ".")
            git(repo, "commit", "-m", "add downstream and fail audit")

            # Verify malformed/fail state first
            rep, scep, scouts = mod.scan_audit_reports(repo, work, unit_re)
            u01 = mod.inspect_unit(repo, exp01, unit_re, rep, scep)
            self.assertEqual(u01["lifecycle"], "REPEAT_FAIL")

            # Now write a NEWER uncommitted PASS report for exp01 (must beat committed FAIL!)
            time.sleep(1.1)
            (audit / "repeat_exp01_v2.md").write_text(
                "- **Role**: `repeat-auditor`\n- **Targets**: `exp01`\n- **Verdict**: `PASS`\n",
                encoding="utf-8",
            )

            # Doc-only edit to exp01/README.md must NOT mark exp02 stale
            (exp01 / "README.md").write_text("# exp01 doc tweak\n", encoding="utf-8")

            proc = subprocess.run(
                ["python3", str(CHECK_LEDGER_PATH), "--root", str(repo), "--work-dir", str(work), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout)
            by_key = {u["unit_key"]: u for u in payload["units"]}
            self.assertEqual(by_key["exp00"]["lifecycle"], "ARCHIVED")
            self.assertEqual(by_key["exp01"]["lifecycle"], "REPEATED_PASS")
            self.assertFalse(by_key["exp01"]["artifact_dirty"])
            self.assertEqual(by_key["exp02"]["stale_reasons"], [])
            self.assertTrue(any("not found" in r for r in by_key["exp04"]["stale_reasons"]))
            self.assertTrue(
                any(
                    n["level"] == "SHORT" and any("exp03" in item for item in n["items"])
                    for n in payload["needs"]
                )
            )

            # Unstaged edit to exp01/metrics.json (porcelain leading space " M ...") MUST mark artifact_dirty & exp02 stale
            (exp01 / "metrics.json").write_text(
                json.dumps({"meta": {"id": "exp01_core"}, "headline_claims": {"score": 0.95}}),
                encoding="utf-8",
            )
            proc2 = subprocess.run(
                ["python3", str(CHECK_LEDGER_PATH), "--root", str(repo), "--work-dir", str(work), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            payload2 = json.loads(proc2.stdout)
            by_key2 = {u["unit_key"]: u for u in payload2["units"]}
            self.assertTrue(by_key2["exp01"]["artifact_dirty"])
            self.assertTrue(
                any("uncommitted" in r for r in by_key2["exp02"]["stale_reasons"]),
                by_key2["exp02"]["stale_reasons"],
            )

    def test_parse_backlog_handles_resolved_stuck(self) -> None:
        mod = load_check_ledger()
        with tempfile.TemporaryDirectory() as tmp:
            bl = Path(tmp) / "BACKLOG.md"
            bl.write_text(
                "| **OBS-01** | `exp01` | `L3` | detail | `OPEN` |\n"
                "| **IDEA-01** | `Explorer` | `OBS-01` | `L3` | **P0** | plan | `OPEN` |\n"
                "| **STUCK-01** | open puzzle | attempts | downstream | condition |\n"
                "| **STUCK-02** | solved puzzle | attempts | downstream | `RESOLVED` |\n"
                "| **DEAD-END-01** | route | `exp01` | proof | condition |\n",
                encoding="utf-8",
            )
            parsed = mod.parse_backlog(bl)
            self.assertEqual(parsed["observations_open"], 1)
            self.assertEqual(len(parsed["ideas_open"]), 1)
            self.assertEqual(parsed["stuck"], ["STUCK-01"])
            self.assertEqual(parsed["resolved_rows"], 1)
            self.assertEqual(parsed["dead_ends"], 1)

    def test_pi_gates_concepts_falsification_boundary_lineage_and_strict_exit(self) -> None:
        mod = load_check_ledger()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init")
            git(repo, "config", "user.email", "test@example.com")
            git(repo, "config", "user.name", "Test User")

            work = repo / "experiments"
            audit = work / "audit"
            audit.mkdir(parents=True)

            # Register concepts: one approved, one pending
            (work / "CONCEPTS.md").write_text(
                "# Concepts\n"
                "| Concept ID | Intuition | Pain | Simpler | Failure | Status |\n"
                "|---|---|---|---|---|---|\n"
                "| `mondrian_calibration` | bucket cal | bias | global | n<50 | `PI_APPROVED` |\n"
                "| `sinkhorn_ot` | smooth match | drift | zscore | prior shift | `PENDING_PI` |\n",
                encoding="utf-8",
            )

            # exp01: superseded by exp02
            exp01 = work / "exp01_old"
            exp01.mkdir()
            (exp01 / "report.md").write_text("# exp01\n", encoding="utf-8")
            (exp01 / "metrics.json").write_text(
                json.dumps({"meta": {"id": "exp01_old", "depth_level": "L3_raw_signal"}}),
                encoding="utf-8",
            )
            (audit / "repeat_exp01.md").write_text(
                "- **Role**: `repeat-auditor`\n- **Targets**: `exp01`\n- **Verdict**: `PASS`\n",
                encoding="utf-8",
            )
            git(repo, "add", ".")
            git(repo, "commit", "-m", "exp01")
            exp01_sha = git(repo, "rev-parse", "--short", "HEAD")

            # exp02: promoted baseline using unapproved concept & missing PI sign-off + hollow sceptic
            exp02 = work / "exp02_promoted"
            exp02.mkdir()
            (exp02 / "report.md").write_text("# exp02\n", encoding="utf-8")
            (exp02 / "metrics.json").write_text(
                json.dumps(
                    {
                        "meta": {
                            "id": "exp02_promoted",
                            "depth_level": "L3_raw_signal",
                            "depends_on": [f"exp01@{exp01_sha}"],
                            "supersedes": "exp01",
                            "blind_eval_status": "blind_unlocked",
                            "lifecycle_status": "verified_baseline",
                            "concepts_used": ["mondrian_calibration", "sinkhorn_ot", "mystery_trick"],
                        }
                    }
                ),
                encoding="utf-8",
            )
            (audit / "repeat_exp02.md").write_text(
                "- **Role**: `repeat-auditor`\n- **Targets**: `exp02`\n- **Verdict**: `PASS`\n",
                encoding="utf-8",
            )
            # Sceptic report with placeholder-only Falsification Boundary must fail check
            (audit / "release_sceptic_exp02.md").write_text(
                "- **Role**: `release-sceptic`\n"
                "- **Targets**: `exp02`\n"
                "- **Verdict**: `SURVIVED`\n\n"
                "## Falsification Boundary\n"
                "- TBD\n",
                encoding="utf-8",
            )
            # Pending PI brief triggers Gate 1
            (work / "PI_BRIEF_wave01.md").write_text(
                "- **Wave**: `wave01`\n"
                "- **Reviewed Units**: `exp01`, `exp02`\n"
                "- **Promotions / Unlocks Approved**: none\n"
                "- **PI Sign-off**: `PENDING_PI`\n",
                encoding="utf-8",
            )
            git(repo, "add", ".")
            git(repo, "commit", "-m", "exp02 violations")

            # --strict-gates must exit 1 and flag all 3 PI gates + falsification boundary
            proc_fail = subprocess.run(
                [
                    "python3",
                    str(CHECK_LEDGER_PATH),
                    "--root",
                    str(repo),
                    "--work-dir",
                    str(work),
                    "--json",
                    "--strict-gates",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)
            payload_fail = json.loads(proc_fail.stdout)
            roles = {n["role"] for n in payload_fail["needs"] if n["level"] == "SHORT"}
            self.assertIn("pi / coordinator (concept-gate)", roles)
            self.assertIn("sceptic (falsification-boundary)", roles)
            self.assertIn("pi / coordinator (promotion-gate)", roles)
            self.assertIn("coordinator / pi (pace-gate)", roles)

            # Verify exact snake_case slug preservation (no underscore stripping!)
            self.assertIn("mondrian_calibration", payload_fail["concepts"]["approved"])
            self.assertIn("sinkhorn_ot", payload_fail["concepts"]["pending"])
            by_key_fail = {u["unit_key"]: u for u in payload_fail["units"]}
            self.assertEqual(
                by_key_fail["exp02"]["meta"]["concepts_used"],
                ["mondrian_calibration", "sinkhorn_ot", "mystery_trick"],
            )

            # Verify lineage separates living exp02 from superseded exp01
            self.assertEqual(len(payload_fail["lineage"]["superseded"]), 1)
            self.assertEqual(payload_fail["lineage"]["superseded"][0]["unit_key"], "exp01")
            self.assertEqual(len(payload_fail["lineage"]["mainline_nodes"]), 1)
            self.assertEqual(payload_fail["lineage"]["mainline_nodes"][0]["unit_key"], "exp02")

            # Now satisfy all 3 PI gates + concrete Falsification Boundary
            (work / "CONCEPTS.md").write_text(
                "# Concepts\n"
                "| Concept ID | Intuition | Pain | Simpler | Failure | Status |\n"
                "|---|---|---|---|---|---|\n"
                "| `mondrian_calibration` | bucket cal | bias | global | n<50 | `PI_APPROVED` |\n"
                "| `sinkhorn_ot` | smooth match | drift | zscore | prior shift | `PI_APPROVED` |\n"
                "| `mystery_trick` | residual damp | osc | plain | extreme noise | `PI_APPROVED` |\n",
                encoding="utf-8",
            )
            (audit / "release_sceptic_exp02.md").write_text(
                "- **Role**: `release-sceptic`\n"
                "- **Targets**: `exp02`\n"
                "- **Verdict**: `SURVIVED`\n\n"
                "## Falsification Boundary\n"
                "- Flips to DISPUTED if bucket count falls below 50 or noise doubles.\n",
                encoding="utf-8",
            )
            (work / "PI_BRIEF_wave01.md").write_text(
                "- **Wave**: `wave01`\n"
                "- **Reviewed Units**: `exp01`, `exp02`\n"
                "- **Promotions / Unlocks Approved**: `exp02`\n"
                "- **PI Sign-off**: `APPROVED`\n",
                encoding="utf-8",
            )

            proc_ok = subprocess.run(
                [
                    "python3",
                    str(CHECK_LEDGER_PATH),
                    "--root",
                    str(repo),
                    "--work-dir",
                    str(work),
                    "--strict-gates",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stdout + proc_ok.stderr)
            self.assertIn("1b. MAINLINE LINEAGE (PI Focus View)", proc_ok.stdout)
            self.assertIn("PI Sign-off=APPROVED", proc_ok.stdout)

    def test_falsification_boundary_and_header_parsing_edge_cases(self) -> None:
        mod = load_check_ledger()
        # False positives that MUST be rejected
        self.assertFalse(
            mod.has_falsification_boundary(
                "## Falsification Boundary\n"
                "- **What would flip this verdict to `DISPUTED`**: TBD\n"
            )
        )
        self.assertFalse(
            mod.has_falsification_boundary("## Falsification Boundary\n<!-- TBD -->\n- TODO: fill later\n")
        )
        self.assertFalse(
            mod.has_falsification_boundary("## Falsification Boundary\n> Guidance quote\n- None identified\n")
        )
        self.assertFalse(mod.has_falsification_boundary("- **Counterfactual**: Tested prior B and claim held.\n"))
        self.assertFalse(mod.has_falsification_boundary("- **Falsification Boundary**: N/A"))

        # Valid boundaries that MUST pass
        self.assertTrue(mod.has_falsification_boundary("- **Falsification Boundary:** SNR < 3"))
        self.assertTrue(
            mod.has_falsification_boundary(
                "## Falsification Boundaries\n"
                "### Noise Regime\n"
                "- SNR < 3\n"
            )
        )

        # Boundary-safe unit ID extraction must ignore aws01/news02/exp100
        ids = mod.extract_unit_ids("see aws01, news02, exp100, exp05, ws02_core", r"(?:exp|ws)\d{2}")
        self.assertEqual(ids, ["exp05", "ws02"])

        # Negated blind_eval_status must NOT be treated as unlocked
        self.assertTrue(mod.is_blind_unlocked("blind_unlocked"))
        self.assertTrue(mod.is_blind_unlocked("unlocked"))
        self.assertFalse(mod.is_blind_unlocked("not_unlocked"))
        self.assertFalse(mod.is_blind_unlocked("still_locked_not_unlocked"))
        self.assertFalse(mod.is_blind_unlocked("val_only"))

    def test_concepts_table_parsing_precedence_and_unused_pending(self) -> None:
        mod = load_check_ledger()
        with tempfile.TemporaryDirectory() as tmp:
            cp = Path(tmp) / "CONCEPTS.md"
            cp.write_text(
                "# Registry\n"
                "```markdown\n"
                "| Concept ID | Status |\n"
                "|---|---|\n"
                "| `fenced_example` | `PENDING_PI` |\n"
                "```\n\n"
                "| Status Legend | Meaning |\n"
                "|---|---|\n"
                "| `PENDING_PI` | Pending PI review |\n\n"
                "| Concept ID | Intuition | Status | Notes |\n"
                "|---|---|---|---|\n"
                "| **`foo_bar`** | good | `PI_APPROVED` | active |\n"
                "| `old_trick` | bad | `REJECTED (was PI_APPROVED)` | dropped |\n"
                "| `bad_typo` | typo | `APPROVED` | forgot PI_ prefix |\n"
                "| `neg_case` | neg | `NOT PI_APPROVED` | blocked |\n"
                "| `future_idea` | proposed | `PENDING_PI` | unused |\n",
                encoding="utf-8",
            )
            parsed = mod.parse_concepts(cp)
            self.assertEqual(parsed["approved"], ["foo_bar"])
            self.assertEqual(parsed["rejected"], ["old_trick"])
            self.assertEqual(parsed["pending"], ["future_idea"])
            self.assertEqual(parsed["unknown"], ["bad_typo", "neg_case"])
            self.assertNotIn("fenced_example", parsed["by_id"])
            self.assertNotIn("pending_pi", parsed["by_id"])
            # Ensure foo_bar does not collide with foobar
            self.assertNotIn("foobar", parsed["by_id"])

    def test_gate3_disputed_sceptic_in_progress_unlock_and_precommit_non_deadlock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init")
            git(repo, "config", "user.email", "test@example.com")
            git(repo, "config", "user.name", "Test User")

            work = repo / "experiments"
            audit = work / "audit"
            audit.mkdir(parents=True)

            # Unused PENDING_PI concept + newly UNCHECKED Explorer unit + draft PENDING_PI brief:
            # --strict-promotion-gates MUST exit 0 (no pre-commit deadlock!), while --strict-gates exits 1.
            (work / "CONCEPTS.md").write_text(
                "| Concept ID | Intuition | Status |\n"
                "|---|---|---|\n"
                "| `future_method` | proposed | `PENDING_PI` |\n",
                encoding="utf-8",
            )
            exp01 = work / "exp01_new"
            exp01.mkdir()
            (exp01 / "report.md").write_text("# exp01\n", encoding="utf-8")
            (exp01 / "metrics.json").write_text(
                json.dumps({"meta": {"id": "exp01_new", "blind_eval_status": "not_unlocked"}}),
                encoding="utf-8",
            )
            (work / "PI_BRIEF_wave01.md").write_text(
                "- **Wave**: `wave01`\n"
                "- **Reviewed Units**: `exp01`\n"
                "- **Promotions / Unlocks Approved**: none (exp01 rejected; see aws01)\n"
                "- **PI Sign-off**: `PENDING_PI`\n",
                encoding="utf-8",
            )
            git(repo, "add", ".")
            git(repo, "commit", "-m", "normal wip")

            p_promo_ok = subprocess.run(
                [
                    "python3",
                    str(CHECK_LEDGER_PATH),
                    "--root",
                    str(repo),
                    "--work-dir",
                    str(work),
                    "--strict-promotion-gates",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_promo_ok.returncode, 0, p_promo_ok.stdout + p_promo_ok.stderr)

            # Now test Gate 3 catching a DISPUTED release-sceptic even when PI approved & boundary present,
            # AND catching an IN_PROGRESS unit that illegally unlocked blind eval.
            exp02 = work / "exp02_disputed_promo"
            exp02.mkdir()
            (exp02 / "report.md").write_text("# exp02\n", encoding="utf-8")
            (exp02 / "metrics.json").write_text(
                json.dumps(
                    {
                        "meta": {
                            "id": "exp02_disputed_promo",
                            "blind_eval_status": "blind_unlocked",
                            "lifecycle_status": "verified_baseline",
                        }
                    }
                ),
                encoding="utf-8",
            )
            (audit / "repeat_exp02.md").write_text(
                "- **Role**: `repeat-auditor`\n- **Targets**: `exp02`\n- **Verdict**: `PASS`\n",
                encoding="utf-8",
            )
            (audit / "release_sceptic_exp02.md").write_text(
                "- **Role**: `release-sceptic`\n"
                "- **Targets**: `exp02`\n"
                "- **Verdict**: `DISPUTED`\n\n"
                "## Falsification Boundary\n"
                "- Fails under 2x noise perturbation.\n",
                encoding="utf-8",
            )
            # Stale DISPUTED release-sceptic + newer val-sceptic SURVIVED must still fail Gate 3
            time.sleep(1.1)
            (audit / "val_sceptic_exp02.md").write_text(
                "- **Role**: `val-sceptic`\n"
                "- **Targets**: `exp02`\n"
                "- **Verdict**: `SURVIVED`\n\n"
                "## Falsification Boundary\n"
                "- Fails when SNR < 3.\n",
                encoding="utf-8",
            )
            exp03 = work / "exp03_inprog_unlock"
            exp03.mkdir()
            (exp03 / "metrics.json").write_text(
                json.dumps({"meta": {"id": "exp03_inprog_unlock", "blind_eval_status": "blind_unlocked"}}),
                encoding="utf-8",
            )
            (work / "PI_BRIEF_wave01.md").write_text(
                "- **Wave**: `wave01`\n"
                "- **Reviewed Units**: `exp01`, `exp02`\n"
                "- **Promotions / Unlocks Approved**: `exp02` (exp03 NOT approved)\n"
                "- **PI Sign-off**: `APPROVED`\n",
                encoding="utf-8",
            )

            p_promo_fail = subprocess.run(
                [
                    "python3",
                    str(CHECK_LEDGER_PATH),
                    "--root",
                    str(repo),
                    "--work-dir",
                    str(work),
                    "--json",
                    "--strict-promotion-gates",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_promo_fail.returncode, 1)
            payload = json.loads(p_promo_fail.stdout)
            promo_need = next(
                n for n in payload["needs"] if n["role"] == "pi / coordinator (promotion-gate)"
            )
            joined = " | ".join(promo_need["items"])
            self.assertIn("exp02", joined)
            self.assertIn("release-sceptic SURVIVED (got DISPUTED)", joined)
            self.assertIn("exp03", joined)
            self.assertIn("IN_PROGRESS", joined)
            # exp03 parenthetical must NOT have been parsed as approved
            self.assertEqual(payload["pi_briefs"][0]["approved_promotions"], ["exp02"])

    def test_pi_brief_negation_multiwave_sorting_and_audit_dir_isolation(self) -> None:
        mod = load_check_ledger()
        unit_re = r"(?:exp|ws)\d{2}"
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            work = repo / "experiments"
            audit = work / "audit"
            audit.mkdir(parents=True)

            # Negated and prose-embedded sign-offs must NOT become APPROVED
            b_neg = work / "PI_BRIEF_wave01.md"
            b_neg.write_text(
                "- **Wave:** `wave01`\n"
                "- **Reviewed Units:** `exp01`\n"
                "- **Promotions / Unlocks Approved:** none (exp01 rejected)\n"
                "- **PI Sign-off:** NOT APPROVED — HOLD pending ablation\n",
                encoding="utf-8",
            )
            p_neg = mod.parse_pi_brief(repo, work, b_neg, unit_re)
            self.assertEqual(p_neg["sign_off"], "HOLD")
            self.assertEqual(p_neg["approved_promotions"], [])

            b_prose = work / "PI_BRIEF_wave02.md"
            b_prose.write_text(
                "- **Wave**: `wave02`\n"
                "- **PI Sign-off**: See notes (HOLD until APPROVED)\n",
                encoding="utf-8",
            )
            p_prose = mod.parse_pi_brief(repo, work, b_prose, unit_re)
            self.assertEqual(p_prose["sign_off"], "HOLD")

            # wave10 must sort after wave2 even if wave2 was edited later
            b_w2 = work / "PI_BRIEF_wave2.md"
            b_w2.write_text("- **Wave**: `wave2`\n- **PI Sign-off**: `APPROVED`\n", encoding="utf-8")
            b_w10 = work / "PI_BRIEF_wave10.md"
            b_w10.write_text("- **Wave**: `wave10`\n- **PI Sign-off**: `PENDING_PI`\n", encoding="utf-8")
            briefs = mod.scan_pi_briefs(repo, work, unit_re)
            self.assertEqual(briefs[-1]["wave"], "wave10")

            # PI_BRIEF inside audit/ must NOT be misclassified as a Sceptic report
            (audit / "PI_BRIEF_wave03_post_sceptic_exp05.md").write_text(
                "- **Wave**: `wave03`\n"
                "- **PI Sign-off**: `PENDING_PI`\n"
                "val-Sceptic SURVIVED on exp05\n",
                encoding="utf-8",
            )
            rep, scep, scouts = mod.scan_audit_reports(repo, work, unit_re)
            self.assertEqual(scep, {})

            # Nonexistent explicit --pi-brief must exit 1
            p_err = subprocess.run(
                [
                    "python3",
                    str(CHECK_LEDGER_PATH),
                    "--root",
                    str(repo),
                    "--work-dir",
                    str(work),
                    "--pi-brief",
                    str(work / "DOES_NOT_EXIST.md"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_err.returncode, 1)

    def test_lineage_superseded_hops_diamond_cycles_and_dead_superseder(self) -> None:
        mod = load_check_ledger()
        # 1. Superseded hop exp01 -> exp02(superseded) -> exp03 + dead exp04 must NOT hide exp03
        units = [
            {
                "unit_key": "exp01",
                "lifecycle": "REPEATED_PASS",
                "meta": {"depends_on": [], "supersedes": None},
                "superseded_by": [],
                "artifact_dirty": False,
                "git_state": "clean",
                "stale_reasons": [],
            },
            {
                "unit_key": "exp02",
                "lifecycle": "REPEATED_PASS",
                "meta": {"depends_on": ["exp01"], "supersedes": None},
                "superseded_by": [],
                "artifact_dirty": False,
                "git_state": "clean",
                "stale_reasons": [],
            },
            {
                "unit_key": "exp03",
                "lifecycle": "SURVIVED",
                "meta": {"depends_on": ["exp02"], "supersedes": "exp02"},
                "superseded_by": [],
                "artifact_dirty": False,
                "git_state": "clean",
                "stale_reasons": [],
            },
            {
                "unit_key": "exp04",
                "lifecycle": "CLOSED_STOPLOSS",
                "meta": {"depends_on": ["exp03"], "supersedes": "exp03"},
                "superseded_by": [],
                "artifact_dirty": False,
                "git_state": "clean",
                "stale_reasons": [],
            },
        ]
        mod.apply_supersedes_and_staleness(Path("."), units)
        self.assertEqual(units[1]["superseded_by"], ["exp03"])
        self.assertEqual(units[2]["superseded_by"], [])  # CLOSED_STOPLOSS exp04 must NOT supersede exp03
        lin = mod.build_lineage(units)
        self.assertTrue(
            any("exp01 -> exp02(superseded) -> exp03" in c for c in lin["mainline_chains"]),
            lin["mainline_chains"],
        )

        # 2. Cycle detection must emit living cyclic nodes with CYCLE marker
        cyc_units = [
            {
                "unit_key": "ws01",
                "lifecycle": "REPEATED_PASS",
                "meta": {"depends_on": ["ws02"]},
                "superseded_by": [],
            },
            {
                "unit_key": "ws02",
                "lifecycle": "REPEATED_PASS",
                "meta": {"depends_on": ["ws01"]},
                "superseded_by": [],
            },
        ]
        lin_cyc = mod.build_lineage(cyc_units)
        self.assertTrue(any("CYCLE" in c for c in lin_cyc["mainline_chains"]), lin_cyc["mainline_chains"])


if __name__ == "__main__":
    unittest.main()
