#!/usr/bin/env python3
"""Universal Read-Only Ledger & Swarm NEEDS Checker for `deep-swarm`.

Works across both scientific/ML research repos (`experiments/expXX_*`) and
software/AI-coding repos (`workstreams/wsXX_*`). Zero external dependencies
(Python 3 stdlib only). Never mutates repository state.

Key features:
  - Scans work units (`expXX_*` / `wsXX_*`), automatically treating `exp00_*` / `ws00_*`
    or `meta.lifecycle_status == "archived"` as ARCHIVED (never false IN_PROGRESS)
  - Parses metadata headers (`Role`, `Targets`, `Verdict`) in audit/sceptic/scout reports,
    explicitly distinguishing `repeat-auditor`, `val-sceptic`, `release-sceptic`, and `scout`
  - Uses LATEST audit/sceptic verdict per unit (prevents ancient FAIL from sticking forever)
  - Respects `meta.supersedes` and terminal `meta.lifecycle_status` (`verified_baseline`,
    `closed_stoploss`, `archived`) so closed/superseded units stop firing active alarms
  - Tracks upstream `STALE` dependencies on code/config/metrics files only (ignores doc-only
    path refactors in `README.md` / `report.md`)
  - Parses `BACKLOG.md` / `RESEARCH_BACKLOG.md` robustly (`OPEN`, `PARTIAL_RESOLVED`,
    `RESOLVED`, `DONE`, `DROPPED (...)`) and falls back to P1 ideas when no P0 ideas exist
  - Re-triggers periodic `Scout` whenever >= 2 new completed units land after the latest Scout
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


ARTIFACT_PATTERNS = (
    "*.py",
    "metrics.json",
    "verdict.json",
    "config*.yaml",
    "config*.yml",
    "config*.json",
)

TERMINAL_STATUSES = {"verified_baseline", "closed_stoploss", "archived", "superseded"}


def parse_depth_rank(depth_level: str | None) -> int | None:
    if not depth_level or not isinstance(depth_level, str):
        return None
    m = re.match(r"^L([1-4])\b|^L([1-4])_", depth_level.strip(), re.IGNORECASE)
    if not m:
        return None
    val = m.group(1) or m.group(2)
    return int(val)


def run_git(repo_root: Path, args: list[str], *, strip: bool = True) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.stdout.strip() if strip else proc.stdout.rstrip("\r\n")
    except OSError:
        return ""


def get_commit_timestamp(repo_root: Path, ref_or_path: str, is_path: bool = False) -> int | None:
    if not ref_or_path:
        return None
    args = ["log", "-n", "1", "--format=%ct"]
    if is_path:
        args.extend(["--", ref_or_path])
    else:
        args.append(ref_or_path)
    out = run_git(repo_root, args)
    try:
        return int(out) if out else None
    except ValueError:
        return None


def is_artifact_file(rel_path_str: str) -> bool:
    name = Path(rel_path_str).name.lower()
    if name in ("metrics.json", "verdict.json"):
        return True
    if name.endswith(".py"):
        return True
    if name.startswith("config") and name.endswith((".yaml", ".yml", ".json")):
        return True
    return False


def get_dir_git_state(repo_root: Path, target_dir: Path) -> dict[str, Any]:
    try:
        rel_str = str(target_dir.relative_to(repo_root))
    except ValueError:
        return {
            "git_state": "external",
            "last_sha": None,
            "artifact_sha": None,
            "artifact_dirty": False,
            "last_ts": None,
        }

    last_sha = run_git(repo_root, ["log", "-n", "1", "--format=%h", "--", rel_str])
    # Code/config/metrics commit only (prevents doc-only edits from causing false STALE)
    pathspecs = [f"{rel_str}/{pat}" for pat in ARTIFACT_PATTERNS]
    artifact_sha = run_git(repo_root, ["log", "-n", "1", "--format=%h", "--", *pathspecs]) or last_sha
    last_ts = get_commit_timestamp(repo_root, artifact_sha) if artifact_sha else None

    status_out = run_git(repo_root, ["status", "--porcelain", "-uall", "--", rel_str], strip=False)
    artifact_dirty = False
    if status_out:
        for line in status_out.splitlines():
            if len(line) < 4:
                continue
            fpath = line[3:].strip().split(" -> ")[-1].strip('"')
            if is_artifact_file(fpath):
                artifact_dirty = True
                break

    if last_ts is None:
        mtimes: list[int] = []
        try:
            for p in target_dir.rglob("*"):
                if p.is_file() and is_artifact_file(p.name):
                    mtimes.append(int(p.stat().st_mtime))
        except OSError:
            pass
        if mtimes:
            last_ts = max(mtimes)

    if not last_sha and status_out:
        state = "untracked"
    elif status_out:
        state = "dirty"
    elif last_sha:
        state = "clean"
    else:
        state = "empty"

    return {
        "git_state": state,
        "last_sha": last_sha or None,
        "artifact_sha": artifact_sha or None,
        "artifact_dirty": artifact_dirty,
        "last_ts": last_ts,
    }


def is_ancestor(repo_root: Path, older_sha: str, newer_sha: str) -> bool | None:
    if not older_sha or not newer_sha:
        return None
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "merge-base", "--is-ancestor", older_sha, newer_sha],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    return None


def auto_detect_work_dir(repo_root: Path) -> Path:
    for c in (repo_root / "experiments", repo_root / "workstreams"):
        if c.is_dir():
            return c
    for child in sorted(repo_root.iterdir()):
        if child.is_dir() and not child.name.startswith("."):
            for sub in ("experiments", "workstreams"):
                p = child / sub
                if p.is_dir():
                    return p
    return repo_root


def auto_detect_backlog(work_dir: Path, repo_root: Path) -> Path:
    for base in (work_dir, repo_root):
        for name in ("RESEARCH_BACKLOG.md", "BACKLOG.md"):
            p = base / name
            if p.is_file():
                return p
    return work_dir / "BACKLOG.md"


def _detect_role(text: str) -> str:
    t = text.lower()
    if "release-sceptic" in t or "release_sceptic" in t:
        return "release-sceptic"
    if "val-sceptic" in t or "val_sceptic" in t:
        return "val-sceptic"
    if "sceptic" in t or "red-team" in t or "red_team" in t:
        return "sceptic"
    if "scout" in t:
        return "scout"
    if "audit" in t or "repeat" in t:
        return "repeat-auditor"
    return "unknown"


VERDICT_PATTERNS = (
    ("PARTIAL_DISPUTED", r"PARTIAL[_\-\s]DISPUTED"),
    ("PASS-WITH-CAVEAT", r"PASS[_\-\s]WITH[_\-\s]CAVEAT"),
    ("DISPUTED", r"DISPUTED"),
    ("SURVIVED", r"SURVIVED"),
    ("FAIL", r"FAIL"),
    ("PASS", r"PASS"),
    ("ADVISORY", r"ADVISORY"),
)


def parse_report_header(md_path: Path, unit_regex: str) -> dict[str, Any]:
    """Parse Role, Targets, and Verdict from top 30 lines of an audit/sceptic/scout report."""
    try:
        head_lines = md_path.read_text(encoding="utf-8", errors="replace").splitlines()[:30]
    except OSError:
        head_lines = []
    head_text = "\n".join(head_lines)
    name_lower = md_path.name.lower()

    # Role detection (explicit header first, filename fallback only if header missing/unknown)
    role_m = re.search(
        r"\*\*(?:Role|Agent|Auditor)\*\*\s*:\s*`?([a-zA-Z0-9_\-\s]+)`?",
        head_text,
        re.IGNORECASE,
    )
    role = _detect_role(role_m.group(1)) if role_m else "unknown"
    if role == "unknown":
        role = _detect_role(name_lower)

    # Verdict detection (leading token match first, then word-boundary fallback)
    verdict = None
    verdict_m = re.search(
        r"\*\*(?:Overall\s+|Final\s+|Audit\s+)?Verdict\*\*\s*:\s*(.+)",
        head_text,
        re.IGNORECASE,
    )
    if verdict_m:
        raw_v = verdict_m.group(1).strip()
        for canonical, pat in VERDICT_PATTERNS:
            if re.match(rf"^[\s`*_\[(\"'~]*({pat})\b", raw_v, re.IGNORECASE):
                verdict = canonical
                break
        if verdict is None:
            for canonical, pat in VERDICT_PATTERNS:
                if re.search(rf"\b({pat})\b", raw_v, re.IGNORECASE):
                    verdict = canonical
                    break
    elif role in ("sceptic", "val-sceptic", "release-sceptic"):
        upper_head = head_text.upper()
        has_disp = bool(re.search(r"\bDISPUTED\b", upper_head))
        has_surv = bool(re.search(r"\bSURVIVED\b", upper_head))
        if has_disp and has_surv:
            verdict = "PARTIAL_DISPUTED"
        elif has_disp:
            verdict = "DISPUTED"
        elif has_surv:
            verdict = "SURVIVED"

    # Target unit extraction (header Targets lines + filename)
    targets: set[str] = set()
    for line in head_lines:
        if re.search(
            r"\*\*(?:Targets?(?:\s+Under\s+Attack|\s+Scope|\s+Experiment)?|Audited\s+Artifact)\*\*",
            line,
            re.IGNORECASE,
        ):
            for hit in re.findall(unit_regex, line, re.IGNORECASE):
                targets.add(hit.lower())
    for hit in re.findall(unit_regex, name_lower, re.IGNORECASE):
        targets.add(hit.lower())

    return {
        "role": role,
        "targets": sorted(targets),
        "verdict": verdict,
    }


def scan_audit_reports(
    repo_root: Path, work_dir: Path, unit_regex: str
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    repeat_by_unit: dict[str, list[dict[str, Any]]] = {}
    sceptic_by_unit: dict[str, list[dict[str, Any]]] = {}
    scout_reports: list[dict[str, Any]] = []

    audit_dirs = [p for p in sorted(work_dir.glob("audit*")) if p.is_dir()]
    if (work_dir / "reviews").is_dir():
        audit_dirs.append(work_dir / "reviews")

    for adir in audit_dirs:
        for md in sorted(adir.glob("*.md")):
            info = parse_report_header(md, unit_regex)
            rel = str(md.relative_to(work_dir))
            try:
                repo_rel = str(md.relative_to(repo_root))
                git_ts = get_commit_timestamp(repo_root, repo_rel, is_path=True)
            except ValueError:
                git_ts = None
            try:
                mtime_ts = int(md.stat().st_mtime)
            except OSError:
                mtime_ts = 0
            entry = {
                "path": rel,
                "role": info["role"],
                "verdict": info["verdict"],
                "targets": info["targets"],
                "git_ts": git_ts,
                "effective_ts": git_ts if git_ts is not None else mtime_ts,
            }
            if info["role"] == "scout":
                scout_reports.append(entry)
            elif info["role"] in ("sceptic", "val-sceptic", "release-sceptic"):
                if info["targets"]:
                    for t in info["targets"]:
                        sceptic_by_unit.setdefault(t, []).append(entry)
                else:
                    sceptic_by_unit.setdefault("_global", []).append(entry)
            elif info["role"] == "repeat-auditor":
                for t in info["targets"]:
                    repeat_by_unit.setdefault(t, []).append(entry)

    # Sort each list chronologically/lexicographically so [-1] is the latest report
    for mapping in (repeat_by_unit, sceptic_by_unit):
        for k in mapping:
            mapping[k].sort(key=lambda e: (e["effective_ts"], e["path"]))
    scout_reports.sort(key=lambda e: (e["effective_ts"], e["path"]))

    return repeat_by_unit, sceptic_by_unit, scout_reports


def inspect_unit(
    repo_root: Path,
    unit_dir: Path,
    unit_regex: str,
    repeat_by_unit: dict[str, list[dict[str, Any]]],
    sceptic_by_unit: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    m = re.match(rf"^({unit_regex})_", unit_dir.name, re.IGNORECASE)
    unit_key = m.group(1).lower() if m else unit_dir.name.lower()
    git_info = get_dir_git_state(repo_root, unit_dir)

    has_readme = (unit_dir / "README.md").is_file()
    has_report = (unit_dir / "report.md").is_file()
    has_handover = (unit_dir / "HANDOVER.md").is_file()

    result_path = None
    for fname in ("metrics.json", "verdict.json"):
        if (unit_dir / fname).is_file():
            result_path = unit_dir / fname
            break

    meta: dict[str, Any] = {}
    has_headline_split = False
    result_error: str | None = None
    is_stoploss = False
    if result_path is not None:
        try:
            data = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if isinstance(data.get("meta"), dict):
                    meta = data["meta"]
                has_headline_split = "headline_claims" in data
                # Detect explicit STOP_LOSS closure in meta or headline_claims
                meta_text = json.dumps(meta).upper()
                if "STOP_LOSS" in meta_text or "STOPLOSS" in meta_text:
                    is_stoploss = True
                hc = data.get("headline_claims")
                if isinstance(hc, dict) and "STOP_LOSS_TRIGGERED" in json.dumps(hc).upper():
                    is_stoploss = True
        except Exception as exc:  # noqa: BLE001
            result_error = str(exc)

    if not is_stoploss and has_report:
        try:
            rep_head = "\n".join((unit_dir / "report.md").read_text(encoding="utf-8", errors="replace").splitlines()[:25])
            if "STOP_LOSS_TRIGGERED" in rep_head.upper():
                is_stoploss = True
        except OSError:
            pass

    explicit_status = (meta.get("lifecycle_status") or meta.get("status") or "").strip().lower()
    is_zero_archive = bool(re.match(r"^(?:exp|ws)00$", unit_key))

    rep_audits = repeat_by_unit.get(unit_key, [])
    scep_audits = sceptic_by_unit.get(unit_key, [])
    latest_rep = rep_audits[-1] if rep_audits else None
    latest_scep = scep_audits[-1] if scep_audits else None

    # Determine lifecycle state (latest verdict wins; exp00 / archived handled cleanly)
    if is_zero_archive or explicit_status == "archived":
        lifecycle = "ARCHIVED"
    elif explicit_status == "verified_baseline":
        lifecycle = "VERIFIED_BASELINE"
    elif explicit_status == "closed_stoploss":
        lifecycle = "CLOSED_STOPLOSS"
    elif has_report and result_path is not None:
        rep_verdict = latest_rep.get("verdict") if latest_rep else None
        if rep_verdict == "FAIL":
            lifecycle = "REPEAT_FAIL"
        elif latest_scep and latest_scep.get("verdict"):
            v = latest_scep["verdict"]
            if v == "DISPUTED":
                lifecycle = "DISPUTED"
            elif v == "PARTIAL_DISPUTED":
                lifecycle = "CLOSED_STOPLOSS" if is_stoploss else "PARTIAL_DISPUTED"
            elif v == "SURVIVED":
                lifecycle = "SURVIVED"
            else:
                lifecycle = "REPEATED_PASS" if rep_verdict in ("PASS", "PASS-WITH-CAVEAT") else "UNCHECKED"
        elif rep_verdict in ("PASS", "PASS-WITH-CAVEAT"):
            lifecycle = "CLOSED_STOPLOSS" if is_stoploss else "REPEATED_PASS"
        else:
            lifecycle = "UNCHECKED"
    else:
        lifecycle = "IN_PROGRESS"

    return {
        "unit_key": unit_key,
        "dir_name": unit_dir.name,
        "lifecycle": lifecycle,
        "git_state": git_info["git_state"],
        "last_sha": git_info["last_sha"],
        "artifact_sha": git_info["artifact_sha"],
        "artifact_dirty": git_info["artifact_dirty"],
        "last_ts": git_info["last_ts"],
        "files": {
            "readme": has_readme,
            "report": has_report,
            "result_json": result_path.name if result_path else None,
            "handover": has_handover,
        },
        "meta": {
            "depth_level": meta.get("depth_level"),
            "depth_rank": parse_depth_rank(meta.get("depth_level")),
            "depends_on": meta.get("depends_on", []),
            "supersedes": meta.get("supersedes"),
            "blind_eval_status": meta.get("blind_eval_status"),
            "lifecycle_status": explicit_status or None,
            "has_headline_split": has_headline_split,
        },
        "result_error": result_error,
        "repeat_audits": rep_audits,
        "sceptic_audits": scep_audits,
        "superseded_by": [],
        "stale_reasons": [],
    }


def apply_supersedes_and_staleness(repo_root: Path, units: list[dict[str, Any]]) -> None:
    by_key = {u["unit_key"]: u for u in units}

    # 1. Propagate `supersedes`
    for u in units:
        sup = u["meta"].get("supersedes")
        sup_list = sup if isinstance(sup, list) else ([sup] if isinstance(sup, str) and sup.strip() else [])
        for target_raw in sup_list:
            tkey = target_raw.strip().lower()
            if tkey in by_key:
                by_key[tkey]["superseded_by"].append(u["unit_key"])

    # 2. Check upstream staleness strictly against code/config/metrics commits (`artifact_sha`)
    for u in units:
        if u["lifecycle"] == "ARCHIVED" or u["superseded_by"]:
            continue
        deps = u["meta"].get("depends_on") or []
        if not isinstance(deps, list):
            continue
        for dep in deps:
            if not isinstance(dep, str):
                continue
            dep_key, pinned_sha = (dep.split("@", 1) if "@" in dep else (dep, ""))
            dep_key = dep_key.strip().lower()
            pinned_sha = pinned_sha.strip()
            upstream = by_key.get(dep_key)
            if upstream is None:
                u["stale_reasons"].append(f"unknown upstream '{dep_key}'")
                continue
            if upstream["artifact_dirty"] or upstream["git_state"] == "untracked":
                u["stale_reasons"].append(f"upstream {dep_key} has uncommitted code/metrics changes")
            up_sha = upstream.get("artifact_sha") or upstream.get("last_sha")
            if pinned_sha and up_sha and not up_sha.startswith(pinned_sha) and not pinned_sha.startswith(up_sha):
                # Only STALE if the upstream artifact commit is strictly newer than pinned_sha
                anc_pinned_older = is_ancestor(repo_root, pinned_sha, up_sha)
                anc_up_older = is_ancestor(repo_root, up_sha, pinned_sha)
                if anc_pinned_older is True and not anc_up_older:
                    u["stale_reasons"].append(
                        f"upstream {dep_key} code/metrics moved ({pinned_sha} -> {up_sha})"
                    )
                elif anc_pinned_older is False and anc_up_older is False:
                    u["stale_reasons"].append(
                        f"upstream {dep_key} diverged from {pinned_sha} (artifact HEAD {up_sha})"
                    )
                elif anc_pinned_older is None:
                    u["stale_reasons"].append(
                        f"upstream {dep_key} pinned commit '{pinned_sha}' not found in git history"
                    )


def parse_backlog(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {
            "exists": False,
            "path": str(path),
            "observations_open": 0,
            "observations_partial": 0,
            "resolved_rows": 0,
            "ideas_open": [],
            "stuck": [],
            "dead_ends": 0,
        }
    text = path.read_text(encoding="utf-8", errors="replace")
    obs_open = 0
    obs_partial = 0
    resolved_rows = 0
    ideas_open: list[dict[str, str]] = []
    stuck: list[str] = []
    dead_ends = 0

    for line in text.splitlines():
        if line.startswith("| **OBS-"):
            cols = [c.strip() for c in line.strip("|").split("|")]
            status_col = cols[-1].upper() if cols else ""
            if re.search(r"\bPARTIAL_RESOLVED\b", status_col):
                obs_partial += 1
            elif re.search(r"\bOPEN\b", status_col):
                obs_open += 1
            elif re.search(r"\b(RESOLVED|DONE)\b", status_col):
                resolved_rows += 1
        elif line.startswith("| **IDEA-"):
            cols = [c.strip() for c in line.strip("|").split("|")]
            status_col = cols[-1].upper() if cols else ""
            if re.search(r"\bOPEN\b", status_col):
                ideas_open.append(
                    {
                        "id": cols[0].replace("**", ""),
                        "role": cols[1].replace("`", "") if len(cols) > 1 else "",
                        "target_level": cols[3].replace("`", "") if len(cols) > 3 else "",
                        "priority": cols[4].replace("**", "") if len(cols) > 4 else "",
                    }
                )
            elif re.search(r"\b(DONE|RESOLVED|DROPPED)\b", status_col):
                resolved_rows += 1
        elif line.startswith("| **STUCK-"):
            cols = [c.strip() for c in line.strip("|").split("|")]
            status_col = cols[-1].upper() if cols else ""
            if cols and re.match(r"^[\s`*_]*(?:RESOLVED|DONE|CLOSED)\b", status_col):
                resolved_rows += 1
            elif cols:
                stuck.append(cols[0].replace("**", ""))
        elif line.startswith("| **DEAD-END-"):
            dead_ends += 1

    return {
        "exists": True,
        "path": str(path),
        "observations_open": obs_open,
        "observations_partial": obs_partial,
        "resolved_rows": resolved_rows,
        "ideas_open": ideas_open,
        "stuck": stuck,
        "dead_ends": dead_ends,
    }


def build_needs(
    units: list[dict[str, Any]],
    backlog: dict[str, Any],
    scout_reports: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    needs: list[dict[str, Any]] = []
    active_units = [u for u in units if u["lifecycle"] != "ARCHIVED"]

    corrupt_results = [f"{u['unit_key']} ({u['result_error']})" for u in active_units if u["result_error"]]
    if corrupt_results:
        needs.append(
            {
                "level": "SHORT",
                "role": "explorer",
                "reason": f"{len(corrupt_results)} unit(s) have invalid/unparseable result JSON.",
                "items": corrupt_results,
            }
        )

    unchecked = [u["unit_key"] for u in active_units if u["lifecycle"] == "UNCHECKED"]
    if unchecked:
        needs.append(
            {
                "level": "SHORT",
                "role": "repeat-auditor",
                "reason": f"{len(unchecked)} completed unit(s) owe Tier-1 Repeat & Integrity audit.",
                "items": unchecked,
            }
        )

    failed = [u["unit_key"] for u in active_units if u["lifecycle"] == "REPEAT_FAIL"]
    if failed:
        needs.append(
            {
                "level": "SHORT",
                "role": "explorer",
                "reason": f"{len(failed)} unit(s) FAILED latest Repeat audit and require fix or Dead-End closure.",
                "items": failed,
            }
        )

    stale = [f"{u['unit_key']} ({'; '.join(u['stale_reasons'])})" for u in active_units if u["stale_reasons"]]
    if stale:
        needs.append(
            {
                "level": "SHORT",
                "role": "synthesiser",
                "reason": f"{len(stale)} downstream unit(s) are STALE due to upstream code/metrics changes.",
                "items": stale,
            }
        )

    # Check blind-unlocked units missing release-sceptic
    missing_release_sceptic = [
        u["unit_key"]
        for u in active_units
        if not u["superseded_by"]
        and u["lifecycle"] not in ("IN_PROGRESS", "CLOSED_STOPLOSS")
        and isinstance(u["meta"].get("blind_eval_status"), str)
        and "unlocked" in u["meta"]["blind_eval_status"].lower()
        and not any(a["role"] in ("release-sceptic", "sceptic") for a in u["sceptic_audits"])
    ]
    if missing_release_sceptic:
        needs.append(
            {
                "level": "SHORT",
                "role": "release-sceptic",
                "reason": f"{len(missing_release_sceptic)} blind-unlocked unit(s) lack a Tier-2 release-Sceptic report.",
                "items": missing_release_sceptic,
            }
        )

    # Active DISPUTED / PARTIAL_DISPUTED (exclude superseded, verified_baseline, and closed_stoploss)
    disputed = [
        u["unit_key"]
        for u in active_units
        if not u["superseded_by"]
        and u["lifecycle"] in ("DISPUTED", "PARTIAL_DISPUTED")
        and (u["meta"].get("lifecycle_status") or "") not in TERMINAL_STATUSES
    ]
    if disputed:
        needs.append(
            {
                "level": "WANTED",
                "role": "explorer / pi-decision",
                "reason": f"{len(disputed)} active unit(s) have unresolved Sceptic DISPUTED findings.",
                "items": disputed,
            }
        )

    in_prog = [
        f"{u['unit_key']} ({u['git_state']}{', HANDOVER' if u['files']['handover'] else ''})"
        for u in active_units
        if u["lifecycle"] == "IN_PROGRESS"
    ]
    if in_prog:
        needs.append(
            {
                "level": "WANTED",
                "role": "explorer",
                "reason": f"{len(in_prog)} unit(s) currently in progress.",
                "items": in_prog,
            }
        )

    # Units passed Repeat but never Sceptic-audited: only flag frontier / post-latest-sceptic units
    # so historical early-wave ablations do not re-trigger after downstream milestones pass Sceptic.
    all_sceptic_ts = [
        a["effective_ts"]
        for u in active_units
        for a in u["sceptic_audits"]
        if a.get("effective_ts")
    ]
    latest_sceptic_ts = max(all_sceptic_ts) if all_sceptic_ts else None
    depended_by_downstream: set[str] = set()
    for u in active_units:
        for dep in u["meta"].get("depends_on") or []:
            if isinstance(dep, str):
                depended_by_downstream.add(dep.split("@", 1)[0].strip().lower())

    need_sceptic = [
        u["unit_key"]
        for u in active_units
        if not u["superseded_by"]
        and u["lifecycle"] == "REPEATED_PASS"
        and not u["sceptic_audits"]
        and u["unit_key"] not in depended_by_downstream
        and (latest_sceptic_ts is None or u["last_ts"] is None or u["last_ts"] > latest_sceptic_ts)
    ]
    if need_sceptic:
        needs.append(
            {
                "level": "WANTED",
                "role": "sceptic (run BEFORE scout)",
                "reason": (
                    f"{len(need_sceptic)} frontier unit(s) passed Repeat audit without Sceptic review "
                    "(required before baseline promotion or Scout finalization)."
                ),
                "items": need_sceptic[-2:],
            }
        )

    # Periodic Scout re-trigger: fire when >= 2 completed units landed after latest Scout report
    completed_units = [u for u in active_units if u["lifecycle"] != "IN_PROGRESS"]
    latest_scout_ts = scout_reports[-1]["effective_ts"] if scout_reports and scout_reports[-1].get("effective_ts") else None
    if not scout_reports and len(completed_units) >= 3:
        needs.append(
            {
                "level": "WANTED",
                "role": "scout",
                "reason": f"{len(completed_units)} units completed with 0 Scout reviews; run Scout after Sceptic settles.",
                "items": ["wave_transition_scout"],
            }
        )
    elif scout_reports:
        if latest_scout_ts is not None:
            newer_units = [u["unit_key"] for u in completed_units if (u["last_ts"] or 0) > latest_scout_ts]
        else:
            newer_units = (
                [u["unit_key"] for u in completed_units[-2:]]
                if len(completed_units) >= 3 * len(scout_reports) + 2
                else []
            )
        if len(newer_units) >= 2:
            needs.append(
                {
                    "level": "WANTED",
                    "role": "scout",
                    "reason": (
                        f"{len(newer_units)} completed unit(s) landed since latest Scout "
                        f"({scout_reports[-1]['path']}); schedule a wave-transition Scout review."
                    ),
                    "items": newer_units,
                }
            )

    recent_ranks = [u["meta"]["depth_rank"] for u in active_units[-3:] if u["meta"]["depth_rank"] is not None]
    if len(recent_ranks) == 3 and all(r <= 2 for r in recent_ranks):
        needs.append(
            {
                "level": "WANTED",
                "role": "explorer (depth-first)",
                "reason": "Last 3 tagged units are all shallow (L1/L2); stop micro-tweaks and move to L3/L4 bottlenecks.",
                "items": [
                    i["id"] for i in backlog["ideas_open"] if "L3" in i["target_level"] or "L4" in i["target_level"]
                ],
            }
        )

    if backlog["resolved_rows"] > 10:
        needs.append(
            {
                "level": "OPEN",
                "role": "synthesiser (hygiene)",
                "reason": (
                    f"BACKLOG.md has {backlog['resolved_rows']} DONE/RESOLVED/DROPPED rows (>10); "
                    "archive older waves to BACKLOG_ARCHIVE.md."
                ),
                "items": [backlog["path"]],
            }
        )

    p0_ideas = [f"{i['id']} [{i['role']}]" for i in backlog["ideas_open"] if "P0" in i["priority"].upper()]
    if p0_ideas:
        needs.append(
            {
                "level": "OPEN",
                "role": "explorer / synthesiser",
                "reason": f"{len(p0_ideas)} P0 idea(s) open in backlog.",
                "items": p0_ideas,
            }
        )
    else:
        p1_ideas = [f"{i['id']} [{i['role']}]" for i in backlog["ideas_open"] if "P1" in i["priority"].upper()]
        if p1_ideas:
            needs.append(
                {
                    "level": "OPEN",
                    "role": "explorer / synthesiser",
                    "reason": f"0 P0 ideas open; {len(p1_ideas)} P1 idea(s) next in backlog.",
                    "items": p1_ideas,
                }
            )

    if backlog["stuck"]:
        needs.append(
            {
                "level": "OPEN",
                "role": "explorer (new-mechanism-only)",
                "reason": (
                    f"{len(backlog['stuck'])} Stuck puzzle(s) open — entry requires genuinely new data, "
                    "mechanism, or discriminating test."
                ),
                "items": backlog["stuck"],
            }
        )

    return needs


def print_human(payload: dict[str, Any]) -> None:
    print("=" * 102)
    print(f"DEEP-SWARM LEDGER & NEEDS SNAPSHOT  |  work_dir: {payload['work_dir']}")
    print("=" * 102)
    print("\n1. WORK UNITS")
    hdr = f"{'UNIT':<7} {'LIFECYCLE':<18} {'GIT':<10} {'ART_SHA':<8} {'DEPTH':<20} {'BLIND':<14} {'R/V/Rel':<9} {'STALE'}"
    print(hdr)
    print("-" * len(hdr))
    for u in payload["units"]:
        depth = u["meta"]["depth_level"] or "untagged"
        blind = u["meta"]["blind_eval_status"] or "-"
        n_r = len(u["repeat_audits"])
        n_v = sum(1 for a in u["sceptic_audits"] if a["role"] == "val-sceptic")
        n_rel = sum(1 for a in u["sceptic_audits"] if a["role"] in ("release-sceptic", "sceptic"))
        rvr = f"{n_r}/{n_v}/{n_rel}"
        stale = "YES" if u["stale_reasons"] else "no"
        lc = u["lifecycle"] + ("*" if u["superseded_by"] else "")
        print(
            f"{u['unit_key']:<7} {lc:<18} {u['git_state']:<10} "
            f"{(u['artifact_sha'] or '-'):<8} {depth[:20]:<20} {blind[:14]:<14} {rvr:<9} {stale}"
        )
        for r in u["stale_reasons"]:
            print(f"        -> STALE: {r}")
        if u["result_error"]:
            print(f"        -> JSON ERROR: {u['result_error']}")

    bl = payload["backlog"]
    print("\n2. BACKLOG SUMMARY")
    if not bl["exists"]:
        print(f"  [MISSING] {bl['path']}")
    else:
        print(
            f"  Open Obs: {bl['observations_open']} (Partial: {bl['observations_partial']}) | "
            f"Open Ideas: {len(bl['ideas_open'])} | Stuck: {len(bl['stuck'])} | "
            f"Dead Ends: {bl['dead_ends']} | Resolved/Dropped: {bl['resolved_rows']}"
        )
        print(f"  Scout reports logged: {len(payload['scout_reports'])}")

    print("\n3. SWARM NEEDS QUEUE (Prioritized)")
    if not payload["needs"]:
        print("  All clear — no debt detected.")
    else:
        for idx, n in enumerate(payload["needs"], start=1):
            items_str = ", ".join(n["items"]) if n["items"] else "-"
            print(f"  {idx}. [{n['level']}] role={n['role']}")
            print(f"     Why  : {n['reason']}")
            print(f"     Items: {items_str}")
    print("  (* in LIFECYCLE indicates unit has been superseded by a newer unit)")
    print("=" * 102)


def main() -> int:
    parser = argparse.ArgumentParser(description="Universal deep-swarm ledger and NEEDS checker.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Repository root path (default: CWD).")
    parser.add_argument("--work-dir", type=Path, default=None, help="Directory holding work units & audit dirs.")
    parser.add_argument("--backlog", type=Path, default=None, help="Path to BACKLOG.md / RESEARCH_BACKLOG.md.")
    parser.add_argument(
        "--unit-regex",
        type=str,
        default=r"(?:exp|ws)\d{2}",
        help="Regex matching work unit prefix (default: '(?:exp|ws)\\d{2}').",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args()

    repo_root = args.root.resolve()
    work_dir = args.work_dir.resolve() if args.work_dir else auto_detect_work_dir(repo_root)
    if not work_dir.is_dir():
        print(f"Error: work directory not found: {work_dir}", file=sys.stderr)
        return 1
    backlog_path = args.backlog.resolve() if args.backlog else auto_detect_backlog(work_dir, repo_root)

    repeat_by_unit, sceptic_by_unit, scout_reports = scan_audit_reports(repo_root, work_dir, args.unit_regex)
    unit_dirs = sorted(
        p for p in work_dir.iterdir() if p.is_dir() and re.match(rf"^{args.unit_regex}_", p.name, re.IGNORECASE)
    )
    units = [inspect_unit(repo_root, d, args.unit_regex, repeat_by_unit, sceptic_by_unit) for d in unit_dirs]
    apply_supersedes_and_staleness(repo_root, units)
    backlog = parse_backlog(backlog_path)
    needs = build_needs(units, backlog, scout_reports)

    payload = {
        "repo_root": str(repo_root),
        "work_dir": str(work_dir),
        "units": units,
        "backlog": backlog,
        "scout_reports": scout_reports,
        "needs": needs,
    }

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print_human(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
