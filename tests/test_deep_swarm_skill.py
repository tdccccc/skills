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


if __name__ == "__main__":
    unittest.main()
