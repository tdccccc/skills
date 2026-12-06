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
  - Enforces the 3 PI Control Gates:
    1. Pace Gate (`PI_BRIEF*.md` sign-off every `--brief-every` completed units)
    2. Complexity Gate (`meta.concepts_used` cross-checked against `PI_APPROVED` rows in `CONCEPTS.md`)
    3. Promotion Gate (`verified_baseline` / `blind_unlocked` require Repeat PASS + Sceptic with
       `Falsification Boundary` + `PI_APPROVED` concepts + `PI_BRIEF` promotion sign-off)
  - Prints a concise Mainline Lineage view separating living nodes from superseded/dead history
  - Supports `--strict-gates` (exit 1 on any `SHORT` violation) for CI / optional `pre-commit` hooks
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


def auto_detect_concepts(work_dir: Path, repo_root: Path) -> Path:
    for base in (work_dir, repo_root):
        p = base / "CONCEPTS.md"
        if p.is_file():
            return p
    return work_dir / "CONCEPTS.md"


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


PLACEHOLDER_VALUES = {"", "tbd", "todo", "n/a", "na", "none", "not applicable", "pending", "placeholder", "-", "..."}
PLACEHOLDER_PREFIX_RE = re.compile(
    r"^(?:tbd|todo|n/?a|none|not\s+applicable|pending|placeholder)\b",
    re.IGNORECASE,
)


def normalize_concept_id(raw: str) -> str:
    """Strip outer Markdown formatting while preserving internal snake_case underscores."""
    s = raw.strip()
    while len(s) >= 2 and s[0] == s[-1] and s[0] in ("`", "*", "_"):
        s = s[1:-1].strip()
    return re.sub(r"[`*]", "", s).strip().lower()


def extract_unit_ids(text: str, unit_regex: str) -> list[str]:
    """Boundary-safe unit ID extraction (rejects false hits like aws01, news02, exp100)."""
    pattern = rf"(?<![a-z0-9])({unit_regex})(?![0-9])"
    seen: list[str] = []
    for m in re.finditer(pattern, text, re.IGNORECASE):
        uid = m.group(1).lower()
        if uid not in seen:
            seen.append(uid)
    return seen


def is_blind_unlocked(val: Any) -> bool:
    """Return True only for non-negated unlocked blind_eval_status values."""
    if not isinstance(val, str):
        return False
    s = val.strip().lower()
    if not s or re.search(r"\b(?:not|never|un|non)[_\-\s]*unlocked\b", s):
        return False
    return bool(re.match(r"^(?:blind[_\-\s]*)?unlocked\b", s))


def _is_substantive_boundary_text(text: str) -> bool:
    cleaned = re.sub(r"^[-*+•\d.\s]+", "", text).strip()
    if not cleaned or re.fullmatch(r"[:|\-\s]+", cleaned):
        return False
    cleaned = re.sub(r"[`*]", "", cleaned).strip()
    # Strip template prompt labels such as "What would flip this verdict to DISPUTED: ..."
    label_m = re.match(
        r"^(?:what\s+would\s+flip[^:]*|(?:falsification|counterfactual)\s+(?:boundar(?:y|ies)|conditions?))\s*:\s*(.*)$",
        cleaned,
        re.IGNORECASE,
    )
    if label_m:
        cleaned = label_m.group(1).strip()
    low = cleaned.strip("_").strip().lower()
    if low in PLACEHOLDER_VALUES or PLACEHOLDER_PREFIX_RE.match(low):
        return False
    return len(low) >= 5 and bool(re.search(r"[a-z0-9]", low))


def has_falsification_boundary(full_text: str) -> bool:
    """Return True if a Sceptic report contains a substantive Falsification/Counterfactual Boundary."""
    text_no_comments = re.sub(r"<!--.*?-->", "", full_text, flags=re.DOTALL)
    lines = text_no_comments.splitlines()
    for idx, line in enumerate(lines):
        # Inline field form: **Falsification Boundary**: <concrete text> (colon inside or outside bold)
        inline_m = re.search(
            r"\*\*(?:Falsification|Counterfactual)\s+(?:Boundar(?:y|ies)|Conditions?):?\*\*\s*:?\s*(.+)",
            line,
            re.IGNORECASE,
        )
        if inline_m and _is_substantive_boundary_text(inline_m.group(1)):
            return True

        # Heading form: ## Falsification Boundary / Boundaries ... followed by non-empty content
        head_m = re.match(
            r"^\s*(#{1,6})\s+.*(?:falsification|counterfactual)\s+(?:boundar(?:y|ies)|conditions?)",
            line,
            re.IGNORECASE,
        )
        if head_m:
            h_level = len(head_m.group(1))
            for nxt in lines[idx + 1 : idx + 30]:
                stripped = nxt.strip()
                if not stripped or stripped.startswith(">"):
                    continue
                sub_m = re.match(r"^\s*(#{1,6})\s+", stripped)
                if sub_m:
                    if len(sub_m.group(1)) <= h_level:
                        break
                    continue
                if _is_substantive_boundary_text(stripped):
                    return True
    return False


def _collect_header_field_value(lines: list[str], idx: int, inline_after_colon: str) -> str:
    """Return inline value plus any immediate indented bullet continuation lines when inline is empty."""
    val = inline_after_colon.strip()
    if val:
        return val
    parts: list[str] = []
    for nxt in lines[idx + 1 : idx + 12]:
        if re.match(r"^\s{2,}[-*+]\s+", nxt):
            parts.append(nxt.strip())
        elif not nxt.strip():
            if parts:
                break
        else:
            break
    return " ".join(parts)


def parse_report_header(md_path: Path, unit_regex: str) -> dict[str, Any]:
    """Parse Role, Targets, Verdict, and (for Sceptics) Falsification Boundary from a report."""
    try:
        full_text = md_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        full_text = ""
    head_lines = full_text.splitlines()[:30]
    head_text = "\n".join(head_lines)
    name_lower = md_path.name.lower()

    # Role detection (explicit header first, filename fallback only if header missing/unknown)
    role_m = re.search(
        r"\*\*(?:Role|Agent|Auditor):?\*\*\s*:?\s*`?([a-zA-Z0-9_\-\s]+)`?",
        head_text,
        re.IGNORECASE,
    )
    role = _detect_role(role_m.group(1)) if role_m else "unknown"
    if role == "unknown":
        role = _detect_role(name_lower)

    # Verdict detection (leading token match first, then word-boundary fallback with negation guard)
    verdict = None
    verdict_m = re.search(
        r"\*\*(?:Overall\s+|Final\s+|Audit\s+)?Verdict:?\*\*\s*:?\s*(.+)",
        head_text,
        re.IGNORECASE,
    )
    if verdict_m:
        raw_v = verdict_m.group(1).strip()
        negated_pass = bool(re.search(r"\bNOT\s+(?:PASS|SURVIVED)\b", raw_v, re.IGNORECASE))
        for canonical, pat in VERDICT_PATTERNS:
            if re.match(rf"^[\s`*_\[(\"'~]*({pat})\b", raw_v, re.IGNORECASE):
                verdict = canonical
                break
        if verdict is None:
            for canonical, pat in VERDICT_PATTERNS:
                if negated_pass and canonical in ("PASS", "PASS-WITH-CAVEAT", "SURVIVED"):
                    continue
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

    # Target unit extraction (header Targets lines + filename, boundary-safe)
    targets: set[str] = set()
    for idx, line in enumerate(head_lines):
        tm = re.search(
            r"\*\*(?:Targets?(?:\s+Under\s+Attack|\s+Scope|\s+Experiment)?|Audited\s+Artifact):?\*\*\s*:?(.*)$",
            line,
            re.IGNORECASE,
        )
        if tm:
            val_text = _collect_header_field_value(head_lines, idx, tm.group(1))
            for hit in extract_unit_ids(val_text, unit_regex):
                targets.add(hit)
    for hit in extract_unit_ids(name_lower, unit_regex):
        targets.add(hit)

    return {
        "role": role,
        "targets": sorted(targets),
        "verdict": verdict,
        "has_falsification_boundary": (
            has_falsification_boundary(full_text)
            if role in ("sceptic", "val-sceptic", "release-sceptic")
            else False
        ),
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
            if md.name.lower().startswith("pi_brief"):
                continue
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
                "has_falsification_boundary": info["has_falsification_boundary"],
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

    raw_concepts = meta.get("concepts_used")
    concepts_used: list[str] = []
    if isinstance(raw_concepts, list):
        raw_items = [c for c in raw_concepts if isinstance(c, str)]
    elif isinstance(raw_concepts, str):
        raw_items = [part for part in raw_concepts.split(",")]
    else:
        raw_items = []
    seen_concepts: set[str] = set()
    for c in raw_items:
        norm = normalize_concept_id(c)
        if norm and norm not in seen_concepts:
            seen_concepts.add(norm)
            concepts_used.append(norm)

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
            "concepts_used": concepts_used,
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

    # 1. Propagate `supersedes` (ignore self-supersedes and dead/failed/incomplete superseders)
    for u in units:
        if u["lifecycle"] in ("IN_PROGRESS", "REPEAT_FAIL", "CLOSED_STOPLOSS"):
            continue
        sup = u["meta"].get("supersedes")
        sup_list = sup if isinstance(sup, list) else ([sup] if isinstance(sup, str) and sup.strip() else [])
        for target_raw in sup_list:
            if not isinstance(target_raw, str):
                continue
            tkey = target_raw.strip().lower()
            if tkey in by_key and tkey != u["unit_key"]:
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


CONCEPT_HEADER_NAMES = {"concept id", "concept", "id", "method", "method id"}
CONCEPT_STATUS_PATTERNS = (
    ("REJECTED", r"(?:REJECTED|RETIRED)"),
    ("PENDING_PI", r"PENDING(?:[_\-\s]PI)?"),
    ("PI_APPROVED", r"PI[_\-\s]APPROVED"),
)


def _parse_concept_status(raw_cell: str) -> str:
    raw = raw_cell.strip()
    if re.search(r"\b(?:NOT|UN|DIS)[\s_\-]*PI[_\-\s]*APPROVED\b", raw, re.IGNORECASE):
        if re.search(r"\b(?:REJECTED|RETIRED)\b", raw, re.IGNORECASE):
            return "REJECTED"
        if re.search(r"\bPENDING(?:[_\-\s]PI)?\b", raw, re.IGNORECASE):
            return "PENDING_PI"
        return "UNKNOWN"
    for canonical, pat in CONCEPT_STATUS_PATTERNS:
        if re.match(rf"^[\s`*_\[(\"'~]*({pat})\b", raw, re.IGNORECASE):
            return canonical
    # Fail-closed fallback order: REJECTED -> PENDING_PI -> PI_APPROVED
    for canonical, pat in CONCEPT_STATUS_PATTERNS:
        if re.search(rf"\b({pat})\b", raw, re.IGNORECASE):
            return canonical
    return "UNKNOWN"


def parse_concepts(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {
            "exists": False,
            "path": str(path),
            "approved": [],
            "pending": [],
            "rejected": [],
            "unknown": [],
            "by_id": {},
        }
    text = path.read_text(encoding="utf-8", errors="replace")
    by_id: dict[str, str] = {}
    in_fence = False
    in_concept_table = False
    status_col_idx = -1

    for line in text.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            in_concept_table = False
            continue
        if in_fence:
            continue
        if not s.startswith("|") or s.count("|") < 3:
            in_concept_table = False
            continue
        cols = [c.strip() for c in s.strip("|").split("|")]
        if not cols:
            continue
        if all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cols):
            continue

        first_norm = normalize_concept_id(cols[0])
        if first_norm in CONCEPT_HEADER_NAMES:
            in_concept_table = True
            status_col_idx = -1
            for idx, col in enumerate(cols):
                if normalize_concept_id(col) == "status":
                    status_col_idx = idx
                    break
            continue

        if not in_concept_table or not first_norm:
            continue
        cell = cols[status_col_idx] if (0 <= status_col_idx < len(cols)) else cols[-1]
        by_id[first_norm] = _parse_concept_status(cell)

    return {
        "exists": True,
        "path": str(path),
        "approved": sorted(k for k, v in by_id.items() if v == "PI_APPROVED"),
        "pending": sorted(k for k, v in by_id.items() if v == "PENDING_PI"),
        "rejected": sorted(k for k, v in by_id.items() if v == "REJECTED"),
        "unknown": sorted(k for k, v in by_id.items() if v == "UNKNOWN"),
        "by_id": by_id,
    }


SIGN_OFF_LEADING_PATTERNS = (
    ("PENDING_PI", r"PENDING[_\-\s]PI"),
    ("HOLD", r"HOLD"),
    ("REDIRECT", r"REDIRECT(?:ED)?"),
    ("APPROVED", r"APPROVED"),
)
SIGN_OFF_FALLBACK_FAIL_CLOSED = (
    ("PENDING_PI", r"PENDING[_\-\s]PI"),
    ("HOLD", r"HOLD"),
    ("REDIRECT", r"REDIRECT(?:ED)?"),
)


def _strip_commentary(value: str) -> str:
    """Strip parenthetical commentary and trailing clauses after ';' or '—' / '--'."""
    no_parens = re.sub(r"\([^)]*\)", " ", value)
    primary = re.split(r"[;—]|--", no_parens, maxsplit=1)[0]
    return primary.strip()


def _extract_wave_num(wave: str | None, filename: str) -> int | None:
    for src in (wave or "", filename):
        m = re.search(r"wave[_\-\s]*(\d+)", src, re.IGNORECASE)
        if m:
            return int(m.group(1))
    if wave:
        m2 = re.search(r"\b(\d+)\b", wave)
        if m2:
            return int(m2.group(1))
    return None


def parse_pi_brief(repo_root: Path, work_dir: Path, md_path: Path, unit_regex: str) -> dict[str, Any]:
    try:
        head_lines = md_path.read_text(encoding="utf-8", errors="replace").splitlines()[:30]
    except OSError:
        head_lines = []
    head_text = "\n".join(head_lines)

    wave_m = re.search(r"\*\*Wave:?\*\*\s*:?\s*`?([^`\n]+)`?", head_text, re.IGNORECASE)
    wave = wave_m.group(1).strip() if wave_m else None
    wave_num = _extract_wave_num(wave, md_path.name)

    reviewed: set[str] = set()
    approved_promotions: set[str] = set()
    for idx, line in enumerate(head_lines):
        rm = re.search(r"\*\*Reviewed\s+Units?:?\*\*\s*:?(.*)$", line, re.IGNORECASE)
        if rm:
            raw_val = _collect_header_field_value(head_lines, idx, rm.group(1))
            cleaned_val = _strip_commentary(raw_val)
            if not re.match(r"^(?:none|n/?a|-)\b", cleaned_val, re.IGNORECASE):
                for hit in extract_unit_ids(cleaned_val, unit_regex):
                    reviewed.add(hit)
        pm = re.search(
            r"\*\*(?:(?:Promotions?(?:\s*[/&]\s*Unlocks?)?|Unlocks?)\s+Approved|Approved\s+Promotions?(?:\s*[/&]\s*Unlocks?)?):?\*\*\s*:?(.*)$",
            line,
            re.IGNORECASE,
        )
        if pm:
            raw_val = _collect_header_field_value(head_lines, idx, pm.group(1))
            cleaned_val = _strip_commentary(raw_val)
            if not re.match(r"^(?:none|n/?a|-)\b", cleaned_val, re.IGNORECASE):
                for hit in extract_unit_ids(cleaned_val, unit_regex):
                    approved_promotions.add(hit)

    sign_off = None
    so_m = re.search(r"\*\*PI\s+Sign[- ]?off:?\*\*\s*:?\s*(.+)", head_text, re.IGNORECASE)
    if so_m:
        raw_so = so_m.group(1).strip()
        if re.search(r"\b(?:NOT|UN|DIS)[\s_\-]*APPROVED\b|\bREJECTED\b", raw_so, re.IGNORECASE):
            sign_off = "HOLD" if re.search(r"\bHOLD\b", raw_so, re.IGNORECASE) else None
        else:
            for canonical, pat in SIGN_OFF_LEADING_PATTERNS:
                if re.match(rf"^[\s`*_\[(\"'~]*({pat})\b", raw_so, re.IGNORECASE):
                    sign_off = canonical
                    break
            if sign_off is None:
                # Fail-closed fallback: never promote prose mentions of "APPROVED" (e.g. "HOLD until APPROVED")
                for canonical, pat in SIGN_OFF_FALLBACK_FAIL_CLOSED:
                    if re.search(rf"\b({pat})\b", raw_so, re.IGNORECASE):
                        sign_off = canonical
                        break

    try:
        rel = str(md_path.relative_to(work_dir))
    except ValueError:
        try:
            rel = str(md_path.relative_to(repo_root))
        except ValueError:
            rel = str(md_path)

    try:
        repo_rel = str(md_path.relative_to(repo_root))
        git_ts = get_commit_timestamp(repo_root, repo_rel, is_path=True)
    except ValueError:
        git_ts = None

    try:
        mtime_ts = int(md_path.stat().st_mtime)
    except OSError:
        mtime_ts = 0

    return {
        "path": rel,
        "wave": wave,
        "wave_num": wave_num,
        "reviewed_units": sorted(reviewed),
        "approved_promotions": sorted(approved_promotions),
        "sign_off": sign_off,
        "git_ts": git_ts,
        "effective_ts": git_ts if git_ts is not None else mtime_ts,
    }


def scan_pi_briefs(
    repo_root: Path,
    work_dir: Path,
    unit_regex: str,
    explicit_paths: list[Path] | None = None,
) -> list[dict[str, Any]]:
    candidates: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                candidates.append(p)

    if explicit_paths:
        for ep in explicit_paths:
            _add(ep)
    else:
        search_dirs = [work_dir, repo_root]
        search_dirs.extend(p for p in sorted(work_dir.glob("audit*")) if p.is_dir())
        if (work_dir / "reviews").is_dir():
            search_dirs.append(work_dir / "reviews")
        for d in search_dirs:
            if not d.is_dir():
                continue
            for p in sorted(d.iterdir()):
                if p.is_file() and p.suffix.lower() == ".md" and p.name.lower().startswith("pi_brief"):
                    _add(p)

    briefs = [parse_pi_brief(repo_root, work_dir, p, unit_regex) for p in candidates]
    briefs.sort(
        key=lambda b: (
            b["wave_num"] if b["wave_num"] is not None else -1,
            b["effective_ts"],
            b["path"],
        )
    )
    return briefs


def build_lineage(units: list[dict[str, Any]]) -> dict[str, Any]:
    living: list[dict[str, Any]] = []
    superseded: list[dict[str, Any]] = []
    closed_or_archived: list[dict[str, Any]] = []
    all_parents_by_key: dict[str, list[str]] = {}
    superseded_keys: set[str] = set()

    for u in units:
        raw_deps = u["meta"].get("depends_on")
        dep_list = raw_deps if isinstance(raw_deps, list) else []
        parents = [
            dep.split("@", 1)[0].strip().lower()
            for dep in dep_list
            if isinstance(dep, str) and dep.strip()
        ]
        all_parents_by_key[u["unit_key"]] = parents

        if u["lifecycle"] in ("ARCHIVED", "CLOSED_STOPLOSS"):
            closed_or_archived.append({"unit_key": u["unit_key"], "lifecycle": u["lifecycle"]})
        elif u["superseded_by"]:
            superseded.append({"unit_key": u["unit_key"], "superseded_by": u["superseded_by"]})
            superseded_keys.add(u["unit_key"])
        else:
            living.append(
                {
                    "unit_key": u["unit_key"],
                    "lifecycle": u["lifecycle"],
                    "parents": parents,
                }
            )

    living_by_key = {n["unit_key"]: n for n in living}
    traversable = set(living_by_key) | superseded_keys

    # Mark living nodes reachable as ancestors of another living node (even through superseded hops)
    def _living_ancestors(start_key: str) -> set[str]:
        found: set[str] = set()
        stack = list(all_parents_by_key.get(start_key, []))
        seen: set[str] = {start_key}
        while stack:
            p = stack.pop()
            if p in seen or p not in traversable:
                continue
            seen.add(p)
            if p in living_by_key:
                found.add(p)
            stack.extend(all_parents_by_key.get(p, []))
        return found

    referenced_living: set[str] = set()
    for n in living:
        referenced_living.update(_living_ancestors(n["unit_key"]))

    chains: list[str] = []
    emitted_living: set[str] = set()
    frontiers = [n for n in living if n["unit_key"] not in referenced_living]

    def _label(k: str) -> str:
        return f"{k}(superseded)" if k in superseded_keys else k

    def _trace(key: str, visited: set[str]) -> tuple[list[str], list[str]]:
        if key in visited:
            return [f"{_label(key)}(cycle)"], []
        if key not in traversable:
            return [key], []
        if key in living_by_key:
            emitted_living.add(key)
        vis2 = visited | {key}
        t_parents = [p for p in all_parents_by_key.get(key, []) if p in traversable]
        if not t_parents:
            return [_label(key)], []
        primary, extra_branches = _trace(t_parents[0], vis2)
        secondary = t_parents[1:]
        if secondary:
            for sp in secondary:
                sp_path, sp_extra = _trace(sp, vis2)
                if len(sp_path) > 1:
                    extra_branches.append(f"{' -> '.join(sp_path)} [branch -> {key}]")
                extra_branches.extend(sp_extra)
            extra_str = ",".join(_label(sp) for sp in secondary)
            return [*primary, f"{_label(key)}(+{extra_str})"], extra_branches
        return [*primary, _label(key)], extra_branches

    for f in frontiers:
        path, extra_branches = _trace(f["unit_key"], set())
        chains.append(f"{' -> '.join(path)} [{f['lifecycle']}]")
        chains.extend(extra_branches)

    # Emit any living nodes caught in dependency cycles (never reached by acyclic frontiers)
    for n in living:
        if n["unit_key"] not in emitted_living:
            path, extra_branches = _trace(n["unit_key"], set())
            chains.append(f"{' -> '.join(path)} [{n['lifecycle']}, CYCLE]")
            chains.extend(extra_branches)

    return {
        "mainline_nodes": living,
        "mainline_chains": chains,
        "superseded": superseded,
        "closed_or_archived": closed_or_archived,
    }


def build_needs(
    units: list[dict[str, Any]],
    backlog: dict[str, Any],
    scout_reports: list[dict[str, Any]],
    concepts: dict[str, Any] | None = None,
    pi_briefs: list[dict[str, Any]] | None = None,
    brief_every: int = 2,
    global_sceptics: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    needs: list[dict[str, Any]] = []
    active_units = [u for u in units if u["lifecycle"] != "ARCHIVED"]
    concepts = concepts or {
        "exists": False,
        "path": "",
        "approved": [],
        "pending": [],
        "rejected": [],
        "unknown": [],
        "by_id": {},
    }
    pi_briefs = pi_briefs or []
    global_sceptics = global_sceptics or []

    corrupt_results = [f"{u['unit_key']} ({u['result_error']})" for u in active_units if u["result_error"]]
    if corrupt_results:
        needs.append(
            {
                "level": "SHORT",
                "role": "explorer (corrupt-json)",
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

    # Gate 2: Complexity / Concept Approval Gate (CONCEPTS.md)
    # Deduplicated: unapproved concepts USED by living units -> SHORT; unused PENDING_PI proposals -> WANTED
    used_unapproved: dict[str, list[str]] = {}
    for u in active_units:
        if u["superseded_by"] or u["lifecycle"] == "CLOSED_STOPLOSS":
            continue
        for c in u["meta"].get("concepts_used") or []:
            status = concepts["by_id"].get(c, "UNLISTED")
            if status != "PI_APPROVED":
                used_unapproved.setdefault(c, []).append(u["unit_key"])

    if used_unapproved:
        concept_items = [
            f"{c} ({concepts['by_id'].get(c, 'UNLISTED')}; used by {', '.join(sorted(set(ukeys)))})"
            for c, ukeys in sorted(used_unapproved.items())
        ]
        needs.append(
            {
                "level": "SHORT",
                "role": "pi / coordinator (concept-gate)",
                "reason": (
                    f"{len(concept_items)} concept(s) used by living unit(s) lack PI_APPROVED status in CONCEPTS.md; "
                    "deliver a 4-line plain-language primer and get PI approval before heavy compute or promotion."
                ),
                "items": concept_items,
            }
        )

    unused_pending_concepts = [
        f"{c} (PENDING_PI in CONCEPTS.md)"
        for c in concepts.get("pending", [])
        if c not in used_unapproved
    ]
    if unused_pending_concepts:
        needs.append(
            {
                "level": "WANTED",
                "role": "pi (concept-approval)",
                "reason": (
                    f"{len(unused_pending_concepts)} proposed concept(s) in CONCEPTS.md are awaiting PI review "
                    "before heavy compute."
                ),
                "items": unused_pending_concepts,
            }
        )

    # Sceptic Falsification Boundary check (no hollow SURVIVED verdicts; covers unit & _global reports)
    missing_boundary = [
        f"{u['unit_key']} ({u['sceptic_audits'][-1]['path']})"
        for u in active_units
        if not u["superseded_by"]
        and u["lifecycle"] not in ("IN_PROGRESS", "CLOSED_STOPLOSS")
        and u["sceptic_audits"]
        and u["sceptic_audits"][-1].get("verdict") in ("SURVIVED", "PARTIAL_DISPUTED", "DISPUTED")
        and not u["sceptic_audits"][-1].get("has_falsification_boundary")
    ]
    for gs in global_sceptics:
        if gs.get("verdict") in ("SURVIVED", "PARTIAL_DISPUTED", "DISPUTED") and not gs.get(
            "has_falsification_boundary"
        ):
            missing_boundary.append(f"_global ({gs['path']})")
    if missing_boundary:
        needs.append(
            {
                "level": "SHORT",
                "role": "sceptic (falsification-boundary)",
                "reason": (
                    f"{len(missing_boundary)} Sceptic report(s) omit a concrete Falsification Boundary "
                    "(what regime/test would flip the verdict to DISPUTED)."
                ),
                "items": missing_boundary,
            }
        )

    # Gate 3: Promotion / Blind-Unlock Gate (Repeat PASS + Sceptic SURVIVED w/ boundary + PI concepts + PI sign-off)
    pi_approved_promotions: set[str] = set()
    for b in pi_briefs:
        if b.get("sign_off") == "APPROVED":
            pi_approved_promotions.update(b.get("approved_promotions") or [])

    promotion_violations: list[str] = []
    for u in active_units:
        is_promoted = u["lifecycle"] == "VERIFIED_BASELINE"
        blind_unlocked = is_blind_unlocked(u["meta"].get("blind_eval_status"))
        if not (is_promoted or blind_unlocked):
            continue
        if not blind_unlocked and (u["superseded_by"] or u["lifecycle"] in ("IN_PROGRESS", "CLOSED_STOPLOSS")):
            continue
        if blind_unlocked and (u["superseded_by"] or u["lifecycle"] == "CLOSED_STOPLOSS"):
            # Historical superseded/closed blind runs are exempt unless also promoted
            if not is_promoted:
                continue

        missing: list[str] = []
        if u["lifecycle"] == "IN_PROGRESS":
            missing.append("completed unit (still IN_PROGRESS)")
        latest_rep = u["repeat_audits"][-1] if u["repeat_audits"] else None
        if not latest_rep or latest_rep.get("verdict") not in ("PASS", "PASS-WITH-CAVEAT"):
            missing.append("repeat-auditor PASS")

        if blind_unlocked:
            rel_audits = [a for a in u["sceptic_audits"] if a["role"] in ("release-sceptic", "sceptic")]
            if not rel_audits:
                missing.append("release-sceptic SURVIVED")
            else:
                latest_rel = rel_audits[-1]
                if latest_rel.get("verdict") != "SURVIVED":
                    missing.append(
                        f"release-sceptic SURVIVED (got {latest_rel.get('verdict') or 'MISSING'})"
                    )
                if not latest_rel.get("has_falsification_boundary"):
                    missing.append("release-sceptic Falsification Boundary")
        else:
            latest_scep = u["sceptic_audits"][-1] if u["sceptic_audits"] else None
            if not latest_scep:
                missing.append("sceptic SURVIVED")
            else:
                if latest_scep.get("verdict") != "SURVIVED":
                    missing.append(
                        f"sceptic SURVIVED (got {latest_scep.get('verdict') or 'MISSING'})"
                    )
                if not latest_scep.get("has_falsification_boundary"):
                    missing.append("sceptic Falsification Boundary")

        bad_concepts = [
            c for c in (u["meta"].get("concepts_used") or []) if concepts["by_id"].get(c) != "PI_APPROVED"
        ]
        if bad_concepts:
            missing.append(f"PI_APPROVED concepts ({', '.join(bad_concepts)})")
        if u["unit_key"] not in pi_approved_promotions:
            missing.append("PI_BRIEF promotion sign-off")

        if missing:
            promotion_violations.append(f"{u['unit_key']} (missing: {', '.join(missing)})")

    if promotion_violations:
        needs.append(
            {
                "level": "SHORT",
                "role": "pi / coordinator (promotion-gate)",
                "reason": (
                    f"{len(promotion_violations)} promoted or blind-unlocked unit(s) failed Gate 3 "
                    "prerequisites (Repeat PASS + Sceptic SURVIVED w/ boundary + PI concepts + PI sign-off)."
                ),
                "items": promotion_violations,
            }
        )

    # Gate 1: Pace Gate (PI_BRIEF sign-off every N audited completed living units; --brief-every 0 disables)
    if brief_every > 0:
        signed_briefs = [b for b in pi_briefs if b.get("sign_off") in ("APPROVED", "REDIRECT")]
        max_signed_wave = max(
            (b["wave_num"] for b in signed_briefs if b["wave_num"] is not None),
            default=None,
        )
        pending_briefs = [
            b
            for b in pi_briefs
            if b.get("sign_off") not in ("APPROVED", "REDIRECT")
            and not (
                b["wave_num"] is not None
                and max_signed_wave is not None
                and b["wave_num"] < max_signed_wave
            )
        ]
        if pending_briefs:
            needs.append(
                {
                    "level": "SHORT",
                    "role": "coordinator / pi (pace-gate)",
                    "reason": (
                        f"{len(pending_briefs)} PI brief(s) awaiting PI sign-off; "
                        "hold a 5-min PI Review Meeting before advancing."
                    ),
                    "items": [f"{b['path']} ({b.get('sign_off') or 'MISSING'})" for b in pending_briefs],
                }
            )
        else:
            settled_living = [
                u
                for u in active_units
                if not u["superseded_by"]
                and u["lifecycle"] not in ("IN_PROGRESS", "UNCHECKED", "REPEAT_FAIL", "CLOSED_STOPLOSS")
            ]

            def _is_briefed(u: dict[str, Any]) -> bool:
                for b in signed_briefs:
                    if b["reviewed_units"]:
                        if u["unit_key"] in b["reviewed_units"]:
                            return True
                    elif u["last_ts"] is not None and u["last_ts"] <= b["effective_ts"]:
                        return True
                return False

            unbriefed = [u["unit_key"] for u in settled_living if not _is_briefed(u)]
            if len(unbriefed) >= brief_every:
                needs.append(
                    {
                        "level": "SHORT",
                        "role": "coordinator / pi (pace-gate)",
                        "reason": (
                            f"{len(unbriefed)} audited living unit(s) landed since last PI sign-off "
                            f"(cap={brief_every}); create PI_BRIEF_waveXX.md and hold a 5-min PI Review Meeting."
                        ),
                        "items": unbriefed,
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
        raw_deps = u["meta"].get("depends_on")
        if isinstance(raw_deps, list):
            for dep in raw_deps:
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

    lin = payload.get("lineage") or {}
    print("\n1b. MAINLINE LINEAGE (PI Focus View)")
    chains = lin.get("mainline_chains") or []
    if chains:
        for ch in chains:
            print(f"  * LIVING    : {ch}")
    else:
        print("  * LIVING    : (none)")
    sup_list = lin.get("superseded") or []
    if sup_list:
        sup_str = ", ".join(f"{s['unit_key']} (by {'/'.join(s['superseded_by'])})" for s in sup_list)
        print(f"  - SUPERSEDED (skip): {sup_str}")
    closed_list = lin.get("closed_or_archived") or []
    if closed_list:
        cl_str = ", ".join(f"{c['unit_key']} ({c['lifecycle']})" for c in closed_list)
        print(f"  - CLOSED/ARCHIVED (skip): {cl_str}")

    bl = payload["backlog"]
    print("\n2. BACKLOG & PI GATES SUMMARY")
    if not bl["exists"]:
        print(f"  [MISSING] {bl['path']}")
    else:
        print(
            f"  Open Obs: {bl['observations_open']} (Partial: {bl['observations_partial']}) | "
            f"Open Ideas: {len(bl['ideas_open'])} | Stuck: {len(bl['stuck'])} | "
            f"Dead Ends: {bl['dead_ends']} | Resolved/Dropped: {bl['resolved_rows']}"
        )
        print(f"  Scout reports logged: {len(payload['scout_reports'])}")
    con = payload.get("concepts") or {}
    if con.get("exists"):
        unk_str = f" | {len(con.get('unknown', []))} UNKNOWN" if con.get("unknown") else ""
        print(
            f"  CONCEPTS.md: {len(con.get('approved', []))} PI_APPROVED | "
            f"{len(con.get('pending', []))} PENDING_PI | {len(con.get('rejected', []))} REJECTED{unk_str}"
        )
    else:
        print("  CONCEPTS.md: not created yet (opt-in until non-trivial methods are declared)")
    briefs = payload.get("pi_briefs") or []
    if briefs:
        lb = briefs[-1]
        print(
            f"  Latest PI Brief: {lb['path']} (Wave={lb.get('wave') or '-'}, "
            f"PI Sign-off={lb.get('sign_off') or 'MISSING'})"
        )
    else:
        print("  Latest PI Brief: none")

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
    parser.add_argument("--concepts", type=Path, default=None, help="Path to CONCEPTS.md.")
    parser.add_argument(
        "--pi-brief",
        type=Path,
        action="append",
        default=None,
        help="Explicit path to a PI_BRIEF*.md file (repeatable for multi-wave briefs).",
    )
    parser.add_argument(
        "--brief-every",
        type=int,
        default=2,
        help="Pace Gate cap: require PI_BRIEF sign-off after this many unbriefed audited units (default: 2; 0 disables).",
    )
    parser.add_argument(
        "--strict-gates",
        action="store_true",
        help="Exit with code 1 if any SHORT-level gate violation is detected (for CI / wave-closure / merge gates).",
    )
    parser.add_argument(
        "--strict-promotion-gates",
        action="store_true",
        help="Exit with code 1 only on promotion/blind-unlock, active unapproved-concept, or corrupt-JSON violations (safe for pre-commit hooks).",
    )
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

    if args.backlog is not None and not args.backlog.resolve().is_file():
        print(f"Error: backlog file not found: {args.backlog}", file=sys.stderr)
        return 1
    if args.concepts is not None and not args.concepts.resolve().is_file():
        print(f"Error: concepts file not found: {args.concepts}", file=sys.stderr)
        return 1
    pi_brief_explicit: list[Path] | None = None
    if args.pi_brief:
        pi_brief_explicit = []
        for p in args.pi_brief:
            rp = p.resolve()
            if not rp.is_file():
                print(f"Error: PI brief file not found: {p}", file=sys.stderr)
                return 1
            pi_brief_explicit.append(rp)

    backlog_path = args.backlog.resolve() if args.backlog else auto_detect_backlog(work_dir, repo_root)
    concepts_path = args.concepts.resolve() if args.concepts else auto_detect_concepts(work_dir, repo_root)

    repeat_by_unit, sceptic_by_unit, scout_reports = scan_audit_reports(repo_root, work_dir, args.unit_regex)
    unit_dirs = sorted(
        p for p in work_dir.iterdir() if p.is_dir() and re.match(rf"^{args.unit_regex}_", p.name, re.IGNORECASE)
    )
    units = [inspect_unit(repo_root, d, args.unit_regex, repeat_by_unit, sceptic_by_unit) for d in unit_dirs]
    apply_supersedes_and_staleness(repo_root, units)
    backlog = parse_backlog(backlog_path)
    concepts = parse_concepts(concepts_path)
    pi_briefs = scan_pi_briefs(repo_root, work_dir, args.unit_regex, explicit_paths=pi_brief_explicit)
    lineage = build_lineage(units)
    needs = build_needs(
        units,
        backlog,
        scout_reports,
        concepts=concepts,
        pi_briefs=pi_briefs,
        brief_every=args.brief_every,
        global_sceptics=sceptic_by_unit.get("_global", []),
    )

    payload = {
        "repo_root": str(repo_root),
        "work_dir": str(work_dir),
        "units": units,
        "lineage": lineage,
        "backlog": backlog,
        "concepts": concepts,
        "pi_briefs": pi_briefs,
        "scout_reports": scout_reports,
        "needs": needs,
    }

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print_human(payload)

    if args.strict_gates:
        short_needs = [n for n in needs if n.get("level") == "SHORT"]
        if short_needs:
            roles = ", ".join(n["role"] for n in short_needs)
            print(
                f"STRICT GATE FAILED: {len(short_needs)} SHORT violation(s) [{roles}]",
                file=sys.stderr,
            )
            return 1
    elif args.strict_promotion_gates:
        promo_roles = {
            "explorer (corrupt-json)",
            "pi / coordinator (concept-gate)",
            "pi / coordinator (promotion-gate)",
        }
        blocking = [n for n in needs if n.get("level") == "SHORT" and n.get("role") in promo_roles]
        if blocking:
            roles = ", ".join(n["role"] for n in blocking)
            print(
                f"PROMOTION GATE FAILED: {len(blocking)} blocking violation(s) [{roles}]",
                file=sys.stderr,
            )
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
