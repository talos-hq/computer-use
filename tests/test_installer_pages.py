"""Unit tests for the computer-use manifest.json catalog and GitHub Pages site."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path
from zipfile import ZipFile

import pytest

from installer.catalog import (
    ASSET_SPECS,
    ONLINE_URL,
    catalog_from_releases,
    parse_sha256sums,
    verify_archive,
)
from installer.site import build_site
from installer.verify_site import verify


def _make_targz(members: tuple[str, ...]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in members:
            payload = b"#!/bin/sh\necho ok\n"
            info = tarfile.TarInfo(name=name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def _make_zip(members: tuple[str, ...]) -> bytes:
    buf = io.BytesIO()
    with ZipFile(buf, "w") as zf:
        for name in members:
            zf.writestr(name, b"MZfake-exe")
    return buf.getvalue()


def _fake_release(version: str = "0.57.2", *, prerelease: bool = False):
    payloads: dict[str, bytes] = {}
    assets = []
    sums_lines = []
    for suffix, (_, _, _, media_type, _, expected) in ASSET_SPECS.items():
        filename = f"computer-use-{version}-{suffix}"
        if media_type == "application/gzip":
            prefix = "" if suffix.startswith("darwin-") else f"computer-use-{version}-{suffix.removesuffix('.tar.gz')}/"
            data = _make_targz(tuple(f"{prefix}{member}" for member in expected))
        else:
            data = _make_zip(expected)
        sha = hashlib.sha256(data).hexdigest()
        url = f"https://github.com/talos-hq/computer-use/releases/download/computer-use-v{version}/{filename}"
        payloads[url] = data
        sums_lines.append(f"{sha}  {filename}")
        assets.append(
            {
                "name": filename,
                "browser_download_url": url,
                "size": len(data),
                "digest": f"sha256:{sha}",
            }
        )
    sums_url = f"https://github.com/talos-hq/computer-use/releases/download/computer-use-v{version}/SHA256SUMS"
    sums_bytes = ("\n".join(sums_lines) + "\n").encode("utf-8")
    payloads[sums_url] = sums_bytes
    assets.append(
        {
            "name": "SHA256SUMS",
            "browser_download_url": sums_url,
            "size": len(sums_bytes),
            "digest": f"sha256:{hashlib.sha256(sums_bytes).hexdigest()}",
        }
    )
    release = {
        "tag_name": f"computer-use-v{version}",
        "draft": False,
        "prerelease": prerelease,
        "published_at": "2026-11-22T23:04:40Z",
        "assets": assets,
    }
    return release, payloads


def test_build_and_verify_site(tmp_path: Path) -> None:
    stable, payloads = _fake_release("0.57.2", prerelease=False)
    pre, pre_payloads = _fake_release("0.57.3", prerelease=True)
    payloads.update(pre_payloads)

    catalog = build_site(
        tmp_path,
        releases=[pre, stable],
        fetch_bytes=lambda url: payloads[url],
        verified_catalog={},
    )
    assert catalog["kind"] == "Catalog"
    assert catalog["tool"] == "computer-use"
    assert catalog["online_url"] == ONLINE_URL
    assert catalog["channels"] == {"latest-stable": "0.57.2"}
    assert len(catalog["releases"]) == 1
    assert len(catalog["releases"][0]["platforms"]) == 7
    assert verify(tmp_path) == "0.57.2"
    assert (tmp_path / ".nojekyll").is_file()


def test_cached_catalog_reuses_verified_assets(tmp_path: Path) -> None:
    stable, payloads = _fake_release("0.57.2", prerelease=False)
    first = catalog_from_releases([stable], fetch_bytes=lambda url: payloads[url])

    fetches: list[str] = []

    def fetch_only_sums(url: str) -> bytes:
        fetches.append(url)
        if not url.endswith("/SHA256SUMS"):
            raise AssertionError(f"should have reused cached asset: {url}")
        return payloads[url]

    second = catalog_from_releases([stable], fetch_bytes=fetch_only_sums, verified_catalog=first)
    assert second == first
    assert len(fetches) == 1


def test_prerelease_only_is_rejected() -> None:
    pre, payloads = _fake_release("0.57.2", prerelease=True)
    with pytest.raises(ValueError, match="no complete installable stable release"):
        catalog_from_releases([pre], fetch_bytes=lambda url: payloads[url])


def test_parse_sha256sums_and_bad_archive() -> None:
    parsed = parse_sha256sums("a" * 64 + "  computer-use-0.57.2-linux-x86_64.tar.gz\n")
    assert parsed == {"computer-use-0.57.2-linux-x86_64.tar.gz": "a" * 64}
    bad_tar = _make_targz(("README.md",))
    with pytest.raises(ValueError, match="missing expected member"):
        verify_archive(bad_tar, "application/gzip", ("computer-use", "cua-driver"))


def test_manifest_json_upstream_validator_if_available(tmp_path: Path) -> None:
    manifest_json = pytest.importorskip("manifest_json")
    from manifest_json.resolve import resolve_in_catalog
    from manifest_json.validate import validate_document

    stable, payloads = _fake_release("0.57.2", prerelease=False)
    catalog = build_site(
        tmp_path,
        releases=[stable],
        fetch_bytes=lambda url: payloads[url],
        verified_catalog={},
    )
    validate_document(catalog)
    for os_name, arch, expected_suffix in (
        ("linux", "x86_64", "linux-x86_64.tar.gz"),
        ("linux", "aarch64", "linux-aarch64.tar.gz"),
        ("darwin", "aarch64", "darwin-arm64.tar.gz"),
        ("darwin", "x86_64", "darwin-x86_64.tar.gz"),
        ("darwin", "universal", "darwin-universal.tar.gz"),
        ("windows", "x86_64", "windows-x86_64.zip"),
        ("windows", "aarch64", "windows-aarch64.zip"),
    ):
        asset = resolve_in_catalog(
            catalog,
            "computer-use",
            {"os": os_name, "arch": arch},
            "latest-stable",
        )
        assert asset["filename"] == f"computer-use-0.57.2-{expected_suffix}"
    assert json.loads((tmp_path / "install" / "manifest.json").read_text(encoding="utf-8")) == catalog
