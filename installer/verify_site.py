"""Verify that generated computer-use Pages match the manifest.json v1 Catalog."""

from __future__ import annotations

import json
import sys
from html.parser import HTMLParser
from pathlib import Path

from installer.catalog import ONLINE_URL, REQUIRED_HOST_TARGETS
from installer.site import CATALOG_HREF, CLUD_URL, REPO_URL, select_downloads


class DownloadLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.downloads: list[dict[str, str]] = []
        self.hrefs: list[str] = []
        self._current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        values = dict(attrs)
        href = values.get("href") or ""
        if href and href != "#":
            self.hrefs.append(href)
        if "release-download" in (values.get("class") or "").split():
            self._current = {
                "os": values.get("data-os") or "",
                "arch": values.get("data-arch") or "",
                "url": href,
                "filename": "",
            }

    def handle_data(self, data: str) -> None:
        if self._current is not None:
            self._current["filename"] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current is not None:
            self.downloads.append(self._current)
            self._current = None


def verify(site: Path) -> str:
    root_html = (site / "index.html").read_text(encoding="utf-8")
    install_html = (site / "install" / "index.html").read_text(encoding="utf-8")
    if root_html != install_html:
        raise ValueError("index.html and install/index.html differ")

    install_manifest_text = (site / "install" / "manifest.json").read_text(encoding="utf-8")
    root_manifest_text = (site / "manifest.json").read_text(encoding="utf-8")
    if install_manifest_text != root_manifest_text:
        raise ValueError("manifest.json and install/manifest.json differ")

    catalog = json.loads(install_manifest_text)
    if catalog.get("kind") != "Catalog" or catalog.get("schema_version") != 1:
        raise ValueError("catalog must be a v1 Catalog")
    if catalog.get("tool") != "computer-use":
        raise ValueError(f"unexpected catalog tool: {catalog.get('tool')!r}")
    if catalog.get("online_url") != ONLINE_URL:
        raise ValueError(f"unexpected online_url: {catalog.get('online_url')!r}")

    expected_version = catalog["channels"]["latest-stable"]
    release = next((r for r in catalog["releases"] if r["version"] == expected_version), None)
    if release is None:
        raise ValueError("latest-stable release missing from releases[]")

    targets = {(p["platform"]["os"], p["platform"]["arch"]) for p in release["platforms"]}
    if not REQUIRED_HOST_TARGETS.issubset(targets):
        raise ValueError(f"latest-stable release missing targets: {REQUIRED_HOST_TARGETS - targets}")
    if len(targets) != len(release["platforms"]):
        raise ValueError("duplicate platform entries in latest-stable release")

    if expected_version not in install_html:
        raise ValueError("landing page does not show latest-stable version")

    parser = DownloadLinks()
    parser.feed(install_html)
    expected_rows = [
        {
            "os": str(row["os"]),
            "arch": str(row["arch"]),
            "url": str(row["url"]),
            "filename": str(row["filename"]),
        }
        for row in select_downloads(catalog)
    ]
    if parser.downloads != expected_rows:
        raise ValueError(f"page downloads differ from catalog: {parser.downloads}")

    allowed_hrefs = {row["url"] for row in expected_rows} | {
        CATALOG_HREF,
        CLUD_URL,
        REPO_URL,
        "https://github.com/zackees/manifest.json",
    }
    for href in parser.hrefs:
        if href not in allowed_hrefs:
            raise ValueError(f"unexpected link on page: {href}")

    return expected_version


if __name__ == "__main__":
    print(verify(Path(sys.argv[1])))
