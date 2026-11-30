from __future__ import annotations

import hashlib
import re
from typing import Any

SEMVER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def classify_semver_bump(old_v: str, new_v: str) -> str:
    m1 = SEMVER_RE.search(old_v or "")
    m2 = SEMVER_RE.search(new_v or "")
    if not m1 or not m2:
        return "minor"
    o_maj, o_min, o_pat = map(int, m1.groups())
    n_maj, n_min, n_pat = map(int, m2.groups())
    if n_maj != o_maj:
        return "major"
    if n_min != o_min:
        return "minor"
    if n_pat != o_pat:
        return "patch"
    return "patch"


def parse_dependency_diffs_from_patch(file_path: str, patch: str) -> list[dict[str, Any]]:
    """
    Parse package.json, package-lock.json, requirements.txt, and pyproject.toml unified diffs
    into structured DependencyDiff dictionaries.
    """
    fname = file_path.lower()
    if not any(fname.endswith(ext) for ext in ("package.json", "package-lock.json", "requirements.txt", "pyproject.toml")):
        return []

    removed: dict[str, str] = {}
    added: dict[str, str] = {}
    lockfile_hash = hashlib.sha256(patch.encode("utf-8")).hexdigest()[:16]

    pkg_json_re = re.compile(r'^\s*"([@a-zA-Z0-9_./-]+)"\s*:\s*"[\^~>=<]*([0-9]+\.[0-9]+\.[0-9]+[^"]*)"')
    req_re = re.compile(r"^\s*([a-zA-Z0-9_.-]+)\s*[=<>~!]+\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?)")

    for line in patch.splitlines():
        if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
            continue
        if line.startswith("-"):
            content = line[1:]
            m = pkg_json_re.search(content) or req_re.search(content)
            if m and m.group(1) not in {"version", "name"}:
                removed[m.group(1)] = m.group(2)
        elif line.startswith("+"):
            content = line[1:]
            m = pkg_json_re.search(content) or req_re.search(content)
            if m and m.group(1) not in {"version", "name"}:
                added[m.group(1)] = m.group(2)

    diffs: list[dict[str, Any]] = []
    for pkg, new_v in added.items():
        old_v = removed.get(pkg, "0.0.0")
        bump = classify_semver_bump(old_v, new_v) if pkg in removed else "added"
        diffs.append({
            "package": pkg,
            "old_version": old_v,
            "new_version": new_v,
            "semver_bump_type": bump,
            "manifest": file_path,
            "lockfile_hash": lockfile_hash,
            "release_note_excerpt": f"Detected {bump} update {old_v} -> {new_v} in {file_path}",
        })
    return diffs
