"""Unit tests for the typed Stage-1 release planner (ci/release_plan.py)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ci.release_plan import (
    ReleaseInputs,
    ReleasePlanError,
    TriggerEvent,
    compute_release_plan,
    main,
)


class ReleasePlanTests(unittest.TestCase):
    def test_tag_push_plans_signed_published_release(self) -> None:
        result = compute_release_plan(
            ReleaseInputs(
                event=TriggerEvent.PUSH,
                github_ref="refs/tags/computer-use-v0.57.3",
                sha="abc123",
                version="0.57.3",
            )
        )
        self.assertEqual(result.notices, ())
        self.assertTrue(result.plan.run_builds)
        self.assertTrue(result.plan.sign)
        self.assertTrue(result.plan.should_publish)
        self.assertFalse(result.plan.prerelease)
        self.assertTrue(result.plan.verify_tag)
        self.assertFalse(result.plan.wheel_release_dispatch)
        self.assertEqual(result.plan.wheel_version, "0.57.3")
        self.assertTrue(result.plan.should_publish_wheels)
        self.assertFalse(result.plan.publish_pages_dispatch)

    def test_tag_push_rejects_version_mismatch(self) -> None:
        with self.assertRaises(ReleasePlanError):
            compute_release_plan(
                ReleaseInputs(
                    event=TriggerEvent.PUSH,
                    github_ref="refs/tags/computer-use-v0.57.2",
                    sha="abc123",
                    version="0.57.3",
                )
            )

    def test_dispatch_non_main_skips_signing_with_notice(self) -> None:
        result = compute_release_plan(
            ReleaseInputs(
                event=TriggerEvent.WORKFLOW_DISPATCH,
                github_ref="refs/heads/feat/test",
                sha="def456",
                version="0.57.3",
                source_ref="feat/test",
                want_sign=True,
                want_publish=False,
                want_prerelease=True,
            )
        )
        self.assertEqual(len(result.notices), 1)
        self.assertTrue(result.plan.run_builds)
        self.assertFalse(result.plan.sign)
        self.assertFalse(result.plan.should_publish)
        self.assertTrue(result.plan.prerelease)
        self.assertFalse(result.plan.verify_tag)

    def test_dispatch_publish_without_sign_fails(self) -> None:
        with self.assertRaises(ReleasePlanError):
            compute_release_plan(
                ReleaseInputs(
                    event=TriggerEvent.WORKFLOW_DISPATCH,
                    github_ref="refs/heads/feat/test",
                    sha="def456",
                    version="0.57.3",
                    source_ref="feat/test",
                    want_sign=True,
                    want_publish=True,
                )
            )

    def test_wheel_release_dispatch_skips_builds(self) -> None:
        result = compute_release_plan(
            ReleaseInputs(
                event=TriggerEvent.WORKFLOW_DISPATCH,
                github_ref="refs/heads/main",
                sha="deadbeef",
                version="0.57.3",
                wheel_release="0.57.2",
                want_publish_wheels=True,
            )
        )
        self.assertFalse(result.plan.run_builds)
        self.assertFalse(result.plan.sign)
        self.assertFalse(result.plan.should_publish)
        self.assertTrue(result.plan.wheel_release_dispatch)
        self.assertEqual(result.plan.wheel_version, "0.57.2")
        self.assertTrue(result.plan.should_publish_wheels)
        self.assertFalse(result.plan.publish_pages_dispatch)

    def test_cli_writes_github_output_json(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cargo_toml = tmp_path / "Cargo.toml"
            cargo_toml.write_text('[workspace.package]\nversion = "0.57.3"\n', encoding="utf-8")
            out_file = tmp_path / "github_output"
            rc = main(
                [
                    "--event-name",
                    "workflow_dispatch",
                    "--github-ref",
                    "refs/heads/main",
                    "--sha",
                    "0123456789abcdef",
                    "--cargo-toml",
                    str(cargo_toml),
                    "--source-ref",
                    "main",
                    "--want-sign",
                    "true",
                    "--want-publish",
                    "true",
                    "--want-prerelease",
                    "true",
                    "--github-output",
                    str(out_file),
                ]
            )
            self.assertEqual(rc, 0)
            lines = out_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith("plan="))
            payload = json.loads(lines[0].removeprefix("plan="))
            self.assertTrue(payload["sign"])
            self.assertTrue(payload["should_publish"])
            self.assertTrue(payload["prerelease"])
            self.assertFalse(payload["verify_tag"])


if __name__ == "__main__":
    unittest.main()
