"""Build the public computer-use manifest.json v1 Catalog from GitHub Releases.

Every release archive is verified against GitHub's published SHA-256 and byte
size, optional SHA256SUMS, and inspected to confirm it contains the expected
computer-use / cua-driver executable before being cataloged.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tarfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile

SCHEMA = "https://zackees.github.io/manifest.json/v1/manifest.schema.json"
ONLINE_URL = "https://talos-hq.github.io/computer-use/install/manifest.json"
ACCEPTED_ONLINE_URLS = (ONLINE_URL,)
# Fetch order: GitHub Pages first, then the latest GitHub Release fallback asset.
INSTALL_CATALOG_URLS = (
    "https://talos-hq.github.io/computer-use/install/manifest.json",
    "https://github.com/talos-hq/computer-use/releases/latest/download/computer-use-manifest.json",
)
REPO_API = "https://api.github.com/repos/talos-hq/computer-use/releases"
GITHUB_API_HOST = "api.github.com"
TAG_PREFIX = "computer-use-v"
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.+-]+)?$")

# suffix -> (os, arch, platform_extra, media_type, provides, expected_binary_suffixes)
ASSET_SPECS: dict[str, tuple[str, str, dict[str, str], str, list[str], tuple[str, ...]]] = {
    "linux-x86_64.tar.gz": (
        "linux",
        "x86_64",
        {"libc": "glibc"},
        "application/gzip",
        ["computer-use", "cua-driver"],
        ("computer-use", "cua-driver"),
    ),
    "linux-aarch64.tar.gz": (
        "linux",
        "aarch64",
        {"libc": "glibc"},
        "application/gzip",
        ["computer-use", "cua-driver"],
        ("computer-use", "cua-driver"),
    ),
    "darwin-arm64.tar.gz": (
        "darwin",
        "aarch64",
        {},
        "application/gzip",
        ["computer-use", "cua-driver"],
        ("ComputerUse.app/Contents/MacOS/computer-use", "ComputerUse.app/Contents/MacOS/cua-driver"),
    ),
    "darwin-x86_64.tar.gz": (
        "darwin",
        "x86_64",
        {},
        "application/gzip",
        ["computer-use", "cua-driver"],
        ("ComputerUse.app/Contents/MacOS/computer-use", "ComputerUse.app/Contents/MacOS/cua-driver"),
    ),
    "darwin-universal.tar.gz": (
        "darwin",
        "universal",
        {},
        "application/gzip",
        ["computer-use", "cua-driver"],
        ("ComputerUse.app/Contents/MacOS/computer-use", "ComputerUse.app/Contents/MacOS/cua-driver"),
    ),
    "windows-x86_64.zip": (
        "windows",
        "x86_64",
        {},
        "application/zip",
        ["computer-use.exe", "cua-driver.exe"],
        ("computer-use.exe", "cua-driver.exe"),
    ),
    "windows-aarch64.zip": (
        "windows",
        "aarch64",
        {},
        "application/zip",
        ["computer-use.exe", "cua-driver.exe"],
        ("computer-use.exe", "cua-driver.exe"),
    ),
}

REQUIRED_HOST_TARGETS: frozenset[tuple[str, str]] = frozenset(
    {
        ("linux", "x86_64"),
        ("linux", "aarch64"),
        ("darwin", "aarch64"),
        ("darwin", "x86_64"),
        ("windows", "x86_64"),
        ("windows", "aarch64"),
    }
)


def version_from_tag(tag_name: str) -> str | None:
    if not tag_name.startswith(TAG_PREFIX):
        return None
    version = tag_name.removeprefix(TAG_PREFIX)
    return version if VERSION_RE.fullmatch(version) else None


def version_key(version: str) -> tuple:
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(.*)$", version)
    if not match:
        raise ValueError(f"invalid version: {version}")
    major, minor, patch, suffix = match.groups()
    prerelease = suffix.split("+", 1)[0].removeprefix("-") if suffix.startswith("-") else ""
    identifiers = tuple(
        (0, int(part)) if part.isdecimal() else (1, part) for part in prerelease.split(".") if part
    )
    return int(major), int(minor), int(patch), int(not prerelease), identifiers


def asset_spec(filename: str, version: str):
    prefix = f"computer-use-{version}-"
    if not filename.startswith(prefix):
        return None
    return ASSET_SPECS.get(filename[len(prefix) :])


def verify_archive(data: bytes, media_type: str, expected_suffixes: tuple[str, ...]) -> None:
    """Confirm the archive unpacks cleanly and contains every required executable."""
    if media_type == "application/gzip":
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            names = [member.name.lstrip("./") for member in archive.getmembers()]
    elif media_type == "application/zip":
        with ZipFile(io.BytesIO(data)) as archive:
            names = [name.lstrip("./") for name in archive.namelist()]
    else:
        raise ValueError(f"unsupported archive media_type: {media_type}")
    for suffix in expected_suffixes:
        if not any(name == suffix or name.endswith(f"/{suffix}") for name in names):
            raise ValueError(f"archive missing expected member ending in {suffix!r}")


def parse_sha256sums(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"malformed SHA256SUMS line: {raw!r}")
        digest, name = parts[0].lower(), parts[1].lstrip("*").strip()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"invalid sha256 in SHA256SUMS: {digest!r}")
        parsed[name] = digest
    return parsed


def _verified_catalog_assets(
    catalog: dict | None,
) -> dict[tuple[str, str], tuple[dict, dict]]:
    if (
        not isinstance(catalog, dict)
        or catalog.get("kind") != "Catalog"
        or catalog.get("schema_version") != 1
        or catalog.get("tool") != "computer-use"
        or catalog.get("online_url") not in ACCEPTED_ONLINE_URLS
    ):
        return {}
    verified: dict[tuple[str, str], tuple[dict, dict]] = {}
    for release in catalog.get("releases") or []:
        if not isinstance(release, dict) or not isinstance(release.get("version"), str):
            continue
        for item in release.get("platforms") or []:
            if not isinstance(item, dict):
                continue
            platform = item.get("platform")
            asset = item.get("asset")
            if (
                isinstance(platform, dict)
                and isinstance(asset, dict)
                and isinstance(asset.get("filename"), str)
            ):
                verified[(release["version"], asset["filename"])] = (platform, asset)
    return verified


def _can_reuse_cached(
    cached: tuple[dict, dict] | None,
    expected_platform: dict,
    filename: str,
    media_type: str,
    provides: list[str],
    url: str,
    size: int | None,
    api_digest: str | None,
    sums_digest: str | None,
) -> str | None:
    if not cached or not isinstance(size, int) or size <= 0:
        return None
    cached_platform, cached_asset = cached
    sha = cached_asset.get("sha256")
    if not (
        isinstance(sha, str)
        and len(sha) == 64
        and all(c in "0123456789abcdef" for c in sha)
    ):
        return None
    if api_digest and api_digest != f"sha256:{sha}":
        return None
    if sums_digest and sums_digest != sha:
        return None
    if not api_digest and not sums_digest:
        return None
    if (
        cached_platform == expected_platform
        and cached_asset.get("filename") == filename
        and cached_asset.get("media_type") == media_type
        and cached_asset.get("size_bytes") == size
        and cached_asset.get("urls") == [url]
        and cached_asset.get("provides") == provides
    ):
        return sha
    return None


def _build_release_platforms(
    release: dict,
    version: str,
    fetch_bytes,
    cached_assets: dict[tuple[str, str], tuple[dict, dict]],
) -> list[dict]:
    assets = release.get("assets", [])
    sums: dict[str, str] = {}
    sums_asset = next((a for a in assets if a.get("name") == "SHA256SUMS"), None)
    if sums_asset is not None:
        sums = parse_sha256sums(fetch_bytes(sums_asset["browser_download_url"]).decode("utf-8"))

    platforms: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for asset in assets:
        filename = asset.get("name", "")
        spec = asset_spec(filename, version)
        if spec is None:
            continue
        os_name, arch, platform_extra, media_type, provides, expected_members = spec
        key = (os_name, arch)
        if key in seen:
            raise ValueError(f"duplicate platform in {version}: {key}")
        seen.add(key)

        url = asset["browser_download_url"]
        size = asset.get("size")
        api_digest = asset.get("digest")
        sums_digest = sums.get(filename)
        expected_platform = {"os": os_name, "arch": arch, **platform_extra}

        reused_sha = _can_reuse_cached(
            cached_assets.get((version, filename)),
            expected_platform,
            filename,
            media_type,
            provides,
            url,
            size,
            api_digest,
            sums_digest,
        )
        if reused_sha:
            digest = reused_sha
            print(f"reused verified release asset: {filename} ({size} bytes)", flush=True)
        else:
            data = fetch_bytes(url)
            digest = hashlib.sha256(data).hexdigest()
            if size != len(data):
                raise ValueError(f"published asset size mismatch: {filename}")
            if api_digest and api_digest != f"sha256:{digest}":
                raise ValueError(f"published asset API digest mismatch: {filename}")
            if sums_digest and sums_digest != digest:
                raise ValueError(f"published asset SHA256SUMS mismatch: {filename}")
            verify_archive(data, media_type, expected_members)
            print(f"verified release asset: {filename} ({len(data)} bytes)", flush=True)

        platforms.append(
            {
                "platform": expected_platform,
                "asset": {
                    "filename": filename,
                    "media_type": media_type,
                    "size_bytes": size,
                    "sha256": digest,
                    "urls": [url],
                    "provides": list(provides),
                },
            }
        )
    platforms.sort(key=lambda item: (item["platform"]["os"], item["platform"]["arch"]))
    return platforms


def catalog_from_releases(
    releases: list[dict],
    fetch_bytes,
    verified_catalog: dict | None = None,
) -> dict:
    cached_assets = _verified_catalog_assets(verified_catalog)
    entries: list[dict] = []
    prereleases: set[str] = set()
    for release in releases:
        version = version_from_tag(release.get("tag_name", ""))
        if not version:
            continue
        if release.get("prerelease"):
            prereleases.add(version)
        if release.get("draft") or release.get("prerelease") or "-" in version:
            continue
        platforms = _build_release_platforms(release, version, fetch_bytes, cached_assets)
        if platforms:
            entries.append(
                {
                    "version": version,
                    "published_at": release["published_at"],
                    "platforms": platforms,
                }
            )
    entries.sort(key=lambda entry: version_key(entry["version"]), reverse=True)
    stable = next(
        (
            entry["version"]
            for entry in entries
            if "-" not in entry["version"]
            and entry["version"] not in prereleases
            and REQUIRED_HOST_TARGETS.issubset(
                {(item["platform"]["os"], item["platform"]["arch"]) for item in entry["platforms"]}
            )
        ),
        None,
    )
    if not stable:
        raise ValueError("no complete installable stable release")
    return {
        "$schema": SCHEMA,
        "kind": "Catalog",
        "schema_version": 1,
        "tool": "computer-use",
        "online_url": ONLINE_URL,
        "channels": {"latest-stable": stable},
        "releases": entries,
    }


def github_token() -> str | None:
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def fetch(url: str) -> bytes:
    request = Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "computer-use-catalog"},
    )
    token = github_token()
    if token and urlsplit(url).hostname == GITHUB_API_HOST:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=60) as response:
        return response.read()


def published_releases(fetch_bytes=fetch) -> list[dict]:
    releases: list[dict] = []
    page = 1
    while True:
        batch = json.loads(fetch_bytes(f"{REPO_API}?per_page=100&page={page}"))
        releases.extend(release for release in batch if not release.get("draft"))
        if len(batch) < 100:
            return releases
        page += 1


def write_catalog(
    destination: Path,
    releases: list[dict],
    fetch_bytes=fetch,
    verified_catalog: dict | None = None,
) -> dict:
    catalog = catalog_from_releases(releases, fetch_bytes, verified_catalog)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    return catalog
