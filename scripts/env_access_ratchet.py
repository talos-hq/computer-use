#!/usr/bin/env python3
"""Shrink-only raw environment-access ratchet and docs/env.json lockstep check (ENV-01..06).

Verifies:
1. ``docs/env.json`` is valid, sorted, and in 1:1 lockstep with both
   ``rust/crates/cua-driver-core/src/env_key.rs`` (Rust ``EnvKey``) and
   ``scripts/_env.py`` (Python ``EnvKey``).
2. No tracked Rust (``*.rs``) or Python (``*.py``) file outside the reviewed
   adapters exceeds its shrink-only ceiling in ``scripts/env_access_baseline.json``,
   and no migrated file (absent from the baseline) re-introduces raw environment access.

Usage:
    python3 scripts/env_access_ratchet.py [--list] [--write-baseline]
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

ROOT = Path(__file__).resolve().parent.parent
ENV_JSON = ROOT / "docs" / "env.json"
RUST_ENV_KEY = ROOT / "rust" / "crates" / "cua-driver-core" / "src" / "env_key.rs"
PY_ENV_KEY = ROOT / "scripts" / "_env.py"
BASELINE_PATH = ROOT / "scripts" / "env_access_baseline.json"

ADAPTERS = frozenset(
    {
        "rust/crates/cua-driver-core/src/env_key.rs",
        "rust/crates/cua-driver-core/src/env_flag.rs",
        "rust/crates/cua-driver/src/env_vars.rs",
        "scripts/_env.py",
    }
)
EXCLUDED_DIR_NAMES = {"target", ".venv", "__pycache__", "node_modules", ".cache"}

RUST_PROCESS_ENV_RE = re.compile(r"\benv\s*::\s*(?:var|var_os|vars|vars_os|set_var|remove_var)\s*\(")
RUST_CHILD_ENV_RE = re.compile(r"\.\s*(?:env|envs|env_remove|env_clear)\s*\(")
RUST_MASK_RE = re.compile(
    r'//[^\n]*|/\*.*?\*/|b?r(#*)".*?"\1|b?"(?:\\.|[^"\\])*"|b?\'(?:\\.|[^\'\\])\'',
    re.DOTALL,
)
PY_OS_ENV_NAMES = frozenset({"environ", "getenv", "putenv", "unsetenv"})


def mask_rust(source: str) -> str:
    """Blank comments and string/char literals while preserving newlines."""
    return RUST_MASK_RE.sub(lambda match: re.sub(r"[^\n]", " ", match.group(0)), source)


def rust_count(source: str) -> int:
    masked = mask_rust(source)
    return len(RUST_PROCESS_ENV_RE.findall(masked)) + len(RUST_CHILD_ENV_RE.findall(masked))


def _adapter_env_call(value: ast.AST, adapters: set[str]) -> bool:
    if isinstance(value, ast.Call):
        func = value.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr in {"snapshot", "child_env"}
            and isinstance(func.value, ast.Name)
            and func.value.id in adapters
        ):
            return True
        if isinstance(func, ast.Name) and func.id in {"child_env", "snapshot"}:
            return True
    return False


def _local_from_adapter(value: ast.AST, parents: dict[ast.AST, ast.AST], adapters: set[str]) -> bool:
    if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name) and value.value.id == "self":
        return True
    if not isinstance(value, ast.Name):
        return False
    scope: ast.AST = value
    while not isinstance(scope, ast.FunctionDef | ast.AsyncFunctionDef):
        if isinstance(scope, ast.Module | ast.Lambda | ast.ClassDef):
            return False
        scope = parents[scope]
    for node in ast.walk(scope):
        if isinstance(node, ast.arg) and node.arg == value.id:
            return True
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == value.id
            and _adapter_env_call(node.value, adapters)
        ):
            return True
    return False


@dataclass(frozen=True)
class _CollectedImports:
    imported: set[str]
    adapters: set[str]


def _collect_imports(tree: ast.AST) -> _CollectedImports:
    imported: set[str] = set()
    adapters: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            imported.update(a.asname or a.name for a in node.names if a.name in PY_OS_ENV_NAMES)
        elif isinstance(node, ast.Import):
            adapters.update(a.asname or a.name for a in node.names if a.name in {"_env", "scripts._env"})
        elif isinstance(node, ast.ImportFrom) and node.module in {
            "scripts",
            "scripts._env",
            "_env",
        }:
            adapters.update(a.asname or a.name for a in node.names if a.name == "_env")
    return _CollectedImports(imported=imported, adapters=adapters)


def _is_raw_python_env_node(
    node: ast.AST,
    imported: set[str],
    adapters: set[str],
    parents: dict[ast.AST, ast.AST],
) -> bool:
    if (
        isinstance(node, ast.Attribute)
        and node.attr in PY_OS_ENV_NAMES
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
    ):
        return True
    if isinstance(node, ast.Name) and node.id in imported and isinstance(node.ctx, ast.Load):
        return True
    if isinstance(node, ast.keyword) and node.arg == "env":
        return not _adapter_env_call(node.value, adapters) and not _local_from_adapter(node.value, parents, adapters)
    return False


def python_count(source: str) -> int:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return 0
    collected = _collect_imports(tree)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    return sum(
        1 for node in ast.walk(tree) if _is_raw_python_env_node(node, collected.imported, collected.adapters, parents)
    )


def is_scanned(path: str) -> bool:
    posix = PurePosixPath(path)
    if any(part in EXCLUDED_DIR_NAMES for part in posix.parts[:-1]):
        return False
    return posix.suffix in {".rs", ".py"}


def count_file(path: str, source: str | None) -> int:
    if source is None or path in ADAPTERS:
        return 0
    if path.endswith(".rs"):
        return rust_count(source)
    if path.endswith(".py"):
        return python_count(source)
    return 0


def tracked_files(root: Path = ROOT) -> list[str]:
    stdout = subprocess.run(
        ["git", "ls-files"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout
    return [path for path in stdout.splitlines() if is_scanned(path)]


@dataclass(frozen=True)
class _EnvRegistry:
    schema_version: int
    key_names: list[str]


def parse_env_registry(path: Path) -> _EnvRegistry | None:
    raw = cast(object, json.loads(path.read_text(encoding="utf-8")))
    if not isinstance(raw, dict):
        return None
    doc = cast(dict[str, object], raw)
    schema_version = doc.get("schema_version")
    keys = doc.get("keys")
    if not isinstance(schema_version, int) or not isinstance(keys, list) or not keys:
        return None
    names: list[str] = []
    for entry in cast(list[object], keys):
        if not isinstance(entry, dict):
            return None
        name = cast(dict[str, object], entry).get("name")
        if not isinstance(name, str):
            return None
        names.append(name)
    return _EnvRegistry(schema_version=schema_version, key_names=names)


def parse_baseline(path: Path) -> dict[str, int]:
    raw = cast(object, json.loads(path.read_text(encoding="utf-8")))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected JSON object")
    parsed: dict[str, int] = {}
    for key, value in cast(dict[object, object], raw).items():
        if isinstance(key, str) and isinstance(value, int):
            parsed[key] = value
    return parsed


def check_registry_lockstep(root: Path = ROOT) -> list[str]:
    """Verify docs/env.json, Rust EnvKey, and Python EnvKey carry identical keys."""
    errors: list[str] = []
    env_json = root / "docs" / "env.json"
    if not env_json.is_file():
        return ["docs/env.json is missing (GEN-035)"]
    registry = parse_env_registry(env_json)
    if registry is None or registry.schema_version != 1 or not registry.key_names:
        return ["docs/env.json: expected schema_version=1 and non-empty keys list"]
    names = registry.key_names
    if names != sorted(set(names)):
        errors.append("docs/env.json: keys must be unique and sorted by name")
    json_set = set(names)

    rust_src = (root / "rust" / "crates" / "cua-driver-core" / "src" / "env_key.rs").read_text(encoding="utf-8")
    rust_names = set(re.findall(r'Self::[A-Za-z0-9_]+\s*=>\s*\{?\s*"([^"]+)"', rust_src))
    if rust_names != json_set:
        missing = sorted(json_set - rust_names)
        extra = sorted(rust_names - json_set)
        errors.append(
            f"rust/crates/cua-driver-core/src/env_key.rs out of sync with docs/env.json "
            f"(missing={missing[:5]}, extra={extra[:5]})"
        )

    py_src = (root / "scripts" / "_env.py").read_text(encoding="utf-8")
    tree = ast.parse(py_src)
    py_names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "EnvKey":
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.Assign)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)
                ):
                    py_names.add(stmt.value.value)
    if py_names != json_set:
        missing = sorted(json_set - py_names)
        extra = sorted(py_names - json_set)
        errors.append(f"scripts/_env.py out of sync with docs/env.json (missing={missing[:5]}, extra={extra[:5]})")
    return errors


def inventory(root: Path = ROOT) -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in tracked_files(root):
        try:
            source = (root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        found = count_file(path, source)
        if found:
            counts[path] = found
    return dict(sorted(counts.items()))


def _check_against_baseline(counts: dict[str, int]) -> list[str]:
    if not BASELINE_PATH.is_file():
        return ["scripts/env_access_baseline.json is missing"]
    failures: list[str] = []
    baseline = parse_baseline(BASELINE_PATH)
    for path, found in counts.items():
        allowed = baseline.get(path, 0)
        if found > allowed:
            failures.append(
                f"{path}: raw env access grew {allowed} -> {found} "
                "(use cua_driver_core::env_key::EnvKey or scripts/_env.py)"
            )
    for path, allowed in sorted(baseline.items()):
        if not (ROOT / path).is_file():
            failures.append(f"{path}: stale entry in scripts/env_access_baseline.json")
        elif counts.get(path, 0) < allowed:
            print(
                f"env_access_ratchet: notice: {path} shrank {allowed} -> {counts.get(path, 0)} "
                "(shrink scripts/env_access_baseline.json to lock in the win)"
            )
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", dest="list_all", action="store_true")
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args(argv)

    lockstep_errors = check_registry_lockstep(ROOT)
    counts = inventory(ROOT)

    if args.write_baseline:
        BASELINE_PATH.write_text(json.dumps(counts, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"env_access_ratchet: wrote baseline with {sum(counts.values())} sites across {len(counts)} files")
        return 1 if lockstep_errors else 0

    if args.list_all:
        print(f"env_access_ratchet: {sum(counts.values())} raw sites in {len(counts)} files")
        for path, found in sorted(counts.items(), key=lambda row: (-row[1], row[0])):
            print(f"  {found:5d} {path}")
        return 0

    failures = [*lockstep_errors, *_check_against_baseline(counts)]
    if failures:
        print("env_access_ratchet: FAIL (ENV-01..06, talos-hq/clud#3612)", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print(
        f"env_access_ratchet: OK ({sum(counts.values())} baselined raw sites across "
        f"{len(counts)} files; 0 regressions; docs/env.json in lockstep)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
