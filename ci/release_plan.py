#!/usr/bin/env python3
"""Typed Stage-1 release planner for `.github/workflows/auto-release.yml` (GEN-043f/g).

Computes a frozen :class:`ReleasePlan` dataclass and emits a single compact JSON
``plan`` output to ``GITHUB_OUTPUT`` so downstream release jobs consume real
typed booleans and strings via ``fromJSON(needs.source.outputs.plan).<field>``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TypedDict, cast

import tomllib

_SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


class TriggerEvent(Enum):
    """GitHub Actions trigger event supported by ``auto-release.yml``."""

    PUSH = "push"
    WORKFLOW_DISPATCH = "workflow_dispatch"
    OTHER = "other"


def parse_trigger_event(raw: str) -> TriggerEvent:
    """Parse raw ``GITHUB_EVENT_NAME`` into a typed :class:`TriggerEvent`."""
    cleaned = raw.strip()
    if cleaned == TriggerEvent.PUSH.value:
        return TriggerEvent.PUSH
    if cleaned == TriggerEvent.WORKFLOW_DISPATCH.value:
        return TriggerEvent.WORKFLOW_DISPATCH
    return TriggerEvent.OTHER


class ReleasePlanWire(TypedDict):
    """JSON wire schema emitted to ``steps.source.outputs.plan``."""

    sha: str
    version: str
    sign: bool
    run_builds: bool
    should_publish: bool
    prerelease: bool
    verify_tag: bool
    wheel_release_dispatch: bool
    wheel_version: str
    should_publish_wheels: bool
    publish_pages_dispatch: bool


@dataclass(frozen=True)
class ReleasePlan:
    """Typed release execution plan consumed by downstream jobs in ``auto-release.yml``."""

    sha: str
    version: str
    sign: bool
    run_builds: bool
    should_publish: bool
    prerelease: bool
    verify_tag: bool
    wheel_release_dispatch: bool
    wheel_version: str
    should_publish_wheels: bool
    publish_pages_dispatch: bool

    def to_wire(self) -> ReleasePlanWire:
        return {
            "sha": self.sha,
            "version": self.version,
            "sign": self.sign,
            "run_builds": self.run_builds,
            "should_publish": self.should_publish,
            "prerelease": self.prerelease,
            "verify_tag": self.verify_tag,
            "wheel_release_dispatch": self.wheel_release_dispatch,
            "wheel_version": self.wheel_version,
            "should_publish_wheels": self.should_publish_wheels,
            "publish_pages_dispatch": self.publish_pages_dispatch,
        }


@dataclass(frozen=True)
class ReleasePlanResult:
    """Computed release plan along with any workflow notices."""

    plan: ReleasePlan
    notices: tuple[str, ...]


@dataclass(frozen=True)
class ReleaseInputs:
    """Typed GitHub Actions trigger metadata and workflow_dispatch inputs."""

    event: TriggerEvent
    github_ref: str
    sha: str
    version: str
    source_ref: str = ""
    want_sign: bool = False
    want_publish: bool = False
    want_prerelease: bool = False
    wheel_release: str = ""
    want_publish_wheels: bool = False
    want_publish_pages: bool = False


class ReleasePlanError(ValueError):
    """Raised when release inputs violate signing or version invariants."""


def _parse_bool_arg(raw: str) -> bool:
    return raw.strip().lower() == "true"


def parse_workspace_version(cargo_toml: Path) -> str:
    """Parse ``[workspace.package].version`` from ``rust/Cargo.toml``."""
    with cargo_toml.open("rb") as handle:
        doc = cast(dict[str, object], tomllib.load(handle))
    workspace_raw = doc.get("workspace")
    if not isinstance(workspace_raw, dict):
        raise ReleasePlanError(f"{cargo_toml}: missing [workspace] table")
    workspace = cast(dict[str, object], workspace_raw)
    package_raw = workspace.get("package")
    if not isinstance(package_raw, dict):
        raise ReleasePlanError(f"{cargo_toml}: missing [workspace.package] table")
    package = cast(dict[str, object], package_raw)
    version = package.get("version")
    if not isinstance(version, str) or not _SEMVER_RE.fullmatch(version):
        raise ReleasePlanError(f"{cargo_toml}: expected three-component semver version, got {version!r}")
    return version


def compute_release_plan(inputs: ReleaseInputs) -> ReleasePlanResult:
    """Compute the typed release plan and any GitHub Actions notices."""
    if not _SEMVER_RE.fullmatch(inputs.version):
        raise ReleasePlanError(f"invalid release version: {inputs.version!r}")

    notices: list[str] = []
    wheel_release = inputs.wheel_release.strip()
    is_push = inputs.event is TriggerEvent.PUSH
    is_dispatch = inputs.event is TriggerEvent.WORKFLOW_DISPATCH
    on_main = inputs.github_ref == "refs/heads/main"

    run_builds = (not wheel_release) and (not inputs.want_publish_pages)

    sign = False
    if run_builds:
        if is_push:
            expected_tag = f"refs/tags/computer-use-v{inputs.version}"
            if inputs.github_ref != expected_tag:
                raise ReleasePlanError(f"push tag {inputs.github_ref!r} does not match {expected_tag!r}")
            sign = True
        elif inputs.want_sign:
            if on_main and inputs.source_ref == "main":
                sign = True
            else:
                notices.append("Signing is available on release tags and dispatches on main using main.")
        if inputs.want_publish and not sign:
            raise ReleasePlanError("Publishing requires a signed build.")

    should_publish = run_builds and sign and (is_push or inputs.want_publish)
    wheel_release_dispatch = is_dispatch and bool(wheel_release)
    should_publish_wheels = is_push or (on_main and inputs.want_publish_wheels)
    publish_pages_dispatch = is_dispatch and inputs.want_publish_pages
    prerelease = (not is_push) and inputs.want_prerelease
    wheel_version = wheel_release if wheel_release else inputs.version

    plan = ReleasePlan(
        sha=inputs.sha,
        version=inputs.version,
        sign=sign,
        run_builds=run_builds,
        should_publish=should_publish,
        prerelease=prerelease,
        verify_tag=is_push,
        wheel_release_dispatch=wheel_release_dispatch,
        wheel_version=wheel_version,
        should_publish_wheels=should_publish_wheels,
        publish_pages_dispatch=publish_pages_dispatch,
    )
    return ReleasePlanResult(plan=plan, notices=tuple(notices))


def _write_github_output(output_path: Path, plan: ReleasePlan) -> None:
    encoded = json.dumps(plan.to_wire(), separators=(",", ":"), sort_keys=True)
    with output_path.open("a", encoding="utf-8") as handle:
        handle.write(f"plan={encoded}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-name", required=True)
    parser.add_argument("--github-ref", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--cargo-toml", type=Path, default=Path("rust/Cargo.toml"))
    parser.add_argument("--source-ref", default="")
    parser.add_argument("--want-sign", default="false")
    parser.add_argument("--want-publish", default="false")
    parser.add_argument("--want-prerelease", default="false")
    parser.add_argument("--wheel-release", default="")
    parser.add_argument("--want-publish-wheels", default="false")
    parser.add_argument("--want-publish-pages", default="false")
    parser.add_argument("--github-output", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        version = parse_workspace_version(args.cargo_toml)
        inputs = ReleaseInputs(
            event=parse_trigger_event(args.event_name),
            github_ref=args.github_ref,
            sha=args.sha,
            version=version,
            source_ref=args.source_ref,
            want_sign=_parse_bool_arg(args.want_sign),
            want_publish=_parse_bool_arg(args.want_publish),
            want_prerelease=_parse_bool_arg(args.want_prerelease),
            wheel_release=args.wheel_release,
            want_publish_wheels=_parse_bool_arg(args.want_publish_wheels),
            want_publish_pages=_parse_bool_arg(args.want_publish_pages),
        )
        result = compute_release_plan(inputs)
    except ReleasePlanError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1

    for notice in result.notices:
        print(f"::notice::{notice}")

    if args.github_output is not None:
        _write_github_output(args.github_output, result.plan)
    else:
        print(json.dumps(result.plan.to_wire(), separators=(",", ":"), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
