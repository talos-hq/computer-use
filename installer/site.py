"""Render the GitHub Pages HTTP release page from a validated manifest.json Catalog."""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

from installer.catalog import (
    INSTALL_CATALOG_URLS,
    ONLINE_URL,
    fetch,
    published_releases,
    write_catalog,
)

CATALOG_HREF = "/computer-use/install/manifest.json"
REPO_URL = "https://github.com/talos-hq/computer-use"
CLUD_URL = "https://clud.bot"

STYLE = """
:root{color-scheme:dark;--bg:#0b0d10;--panel:#12151c;--line:#c89b6338;--text:#ede6d9;--muted:#b7afa2;
--bronze:#c89b63;--gold:#e4c89a;--accent-ink:#14100a;--focus:#e4c89a;
--mono:"IBM Plex Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(64rem 34rem at 50% -12rem,#c89b6320 0,var(--bg) 68%)
var(--bg);color:var(--text);font:16px/1.6 "Space Grotesk",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:58rem;margin:0 auto;padding:clamp(1.25rem,4vw,3.5rem) clamp(1rem,4vw,2rem) 3rem}
a{color:var(--gold);text-underline-offset:4px}
code,.mono{font-family:var(--mono);font-size:.89em;overflow-wrap:anywhere}
.brand{display:flex;align-items:center;gap:.65rem;font-family:var(--mono);font-weight:700;font-size:1.05rem;
letter-spacing:.04em}
.brand .prompt{color:var(--bronze)}
.brand-links{margin-left:auto;display:flex;align-items:center;gap:.75rem;flex-wrap:wrap}
.version{font-size:.8rem;font-weight:500;color:var(--gold);
border:1px solid var(--line);border-radius:999px;padding:.15rem .7rem}
.eyebrow{font-family:var(--mono);font-size:.76rem;letter-spacing:.16em;text-transform:uppercase;
color:var(--bronze);margin:2.25rem 0 .5rem}
.hero h1{font-size:clamp(2.1rem,5.5vw,3.3rem);line-height:1.08;margin:0 0 .85rem;letter-spacing:-.03em}
.hero h1 em{color:var(--bronze);font-style:normal}
.hero p{color:var(--muted);font-size:1.06rem;max-width:46rem;margin:0}
.card{background:linear-gradient(150deg,#151922,#0c0e13);border:1px solid var(--line);border-radius:12px;
padding:clamp(1.15rem,3vw,1.8rem);margin:1.5rem 0}
.card h2{font-size:1.08rem;letter-spacing:.03em;color:var(--gold);margin:0 0 1rem}
.chip{display:inline-block;font-family:var(--mono);font-size:.86rem;color:var(--muted);background:#0c0f15;
border:1px solid var(--line);border-radius:999px;padding:.35rem .9rem;margin:0 0 1rem}
.chip::before{content:"";display:inline-block;width:.48rem;height:.48rem;border-radius:50%;
background:var(--bronze);margin-right:.55rem;vertical-align:.08em}
.button{display:flex;flex-direction:column;gap:.15rem;width:100%;
background:linear-gradient(110deg,#b58650,#efd2a2,#b58650);
color:var(--accent-ink);text-decoration:none;padding:1rem 1.25rem;border-radius:8px;
font-weight:700;font-size:1.05rem;min-height:48px}
.button:hover{filter:brightness(1.06)}
.button .mono{font-weight:500;font-size:.85rem;opacity:.85}
table{width:100%;border-collapse:collapse;font-size:.9rem}
th,td{text-align:left;padding:.58rem .6rem;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--bronze);font-family:var(--mono);font-size:.78rem;text-transform:uppercase;letter-spacing:.08em}
pre{background:#07090d;border:1px solid var(--line);border-radius:8px;padding:.85rem 1rem;overflow-x:auto}
footer{color:var(--muted);font-size:.85rem;margin-top:2.25rem;padding-top:1.25rem;border-top:1px solid var(--line);
display:flex;gap:.75rem;flex-wrap:wrap}
:focus-visible{outline:3px solid var(--focus);outline-offset:3px;border-radius:4px}
"""

DETECT_SCRIPT = """
(function(){
  var btn = document.getElementById("primary-download");
  var chip = document.getElementById("detected-chip");
  var links = Array.prototype.slice.call(document.querySelectorAll("a.release-download"));
  if (!btn || !chip || !links.length) return;
  function choose(os, arch) {
    return links.find(function(a){ return a.dataset.os === os && a.dataset.arch === arch; })
        || links.find(function(a){ return a.dataset.os === os && a.dataset.arch === "universal"; });
  }
  function apply(os, arch, label) {
    var hit = choose(os, arch);
    if (!hit) return;
    btn.href = hit.href;
    btn.querySelector(".label").textContent = "Download for " + label;
    btn.querySelector(".mono").textContent = hit.textContent.trim();
    chip.textContent = "Detected: " + label;
    btn.hidden = false;
  }
  var ua = navigator.userAgent || "";
  var plat = (navigator.platform || "").toLowerCase();
  if (navigator.userAgentData && navigator.userAgentData.getHighEntropyValues) {
    navigator.userAgentData.getHighEntropyValues(["architecture"]).then(function(h){
      var p = (navigator.userAgentData.platform || "").toLowerCase();
      var arch = (h.architecture || "").toLowerCase() === "arm" ? "aarch64" : "x86_64";
      if (p.indexOf("mac") >= 0) apply("darwin", arch, "macOS (" + arch + ")");
      else if (p.indexOf("win") >= 0) apply("windows", arch, "Windows (" + arch + ")");
      else if (p.indexOf("linux") >= 0) apply("linux", arch, "Linux (" + arch + ")");
    }).catch(function(){});
    return;
  }
  if (plat.indexOf("mac") >= 0) apply("darwin", "universal", "macOS (Universal)");
  else if (plat.indexOf("win") >= 0) apply("windows", /arm64|aarch64/i.test(ua) ? "aarch64" : "x86_64", "Windows");
  else if (plat.indexOf("linux") >= 0) apply("linux", /aarch64|arm64/i.test(ua) ? "aarch64" : "x86_64", "Linux");
})();
""".strip()

PLATFORM_LABELS = {
    ("linux", "x86_64"): "Linux (x86_64, glibc 2.17+)",
    ("linux", "aarch64"): "Linux (aarch64, glibc 2.17+)",
    ("darwin", "aarch64"): "macOS (Apple Silicon)",
    ("darwin", "x86_64"): "macOS (Intel)",
    ("darwin", "universal"): "macOS (Universal)",
    ("windows", "x86_64"): "Windows (x86_64)",
    ("windows", "aarch64"): "Windows (ARM64)",
}


def select_downloads(catalog: dict) -> list[dict[str, str | int]]:
    version = catalog["channels"]["latest-stable"]
    release = next((item for item in catalog["releases"] if item["version"] == version), None)
    if release is None:
        raise ValueError("latest-stable release is absent from catalog")
    rows = []
    for item in release["platforms"]:
        platform = item["platform"]
        asset = item["asset"]
        rows.append(
            {
                "os": platform["os"],
                "arch": platform["arch"],
                "filename": asset["filename"],
                "sha256": asset["sha256"],
                "size_bytes": asset["size_bytes"],
                "url": asset["urls"][0],
            }
        )
    order = {"darwin": 0, "linux": 1, "windows": 2}
    return sorted(rows, key=lambda r: (order.get(str(r["os"]), 9), str(r["arch"])))


def render_page(catalog: dict) -> str:
    version = html.escape(catalog["channels"]["latest-stable"])
    downloads = select_downloads(catalog)
    rows_html = []
    for row in downloads:
        label = html.escape(
            PLATFORM_LABELS.get((str(row["os"]), str(row["arch"])), f"{row['os']} {row['arch']}")
        )
        url = html.escape(str(row["url"]), quote=True)
        filename = html.escape(str(row["filename"]))
        sha = html.escape(str(row["sha256"]))
        mb = int(row["size_bytes"]) / 1_000_000
        rows_html.append(
            "<tr>"
            f"<td>{label}</td>"
            f'<td><a class="release-download" data-os="{html.escape(str(row["os"]), quote=True)}" '
            f'data-arch="{html.escape(str(row["arch"]), quote=True)}" '
            f'href="{url}">{filename}</a></td>'
            f"<td>{mb:.1f} MB</td>"
            f'<td><code title="{sha}">{sha[:16]}...</code></td>'
            "</tr>"
        )
    table_body = "\n".join(rows_html)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0b0d10">
<title>Talos HQ Computer Use — Releases &amp; manifest.json</title>
<style>{STYLE}</style>
</head>
<body>
<main>
  <div class="brand">
    <span class="prompt">&gt;_</span>
    <span>talos-hq/computer-use</span>
    <span class="brand-links">
      <a href="{CLUD_URL}">clud.bot</a>
      <span class="version">v{version}</span>
    </span>
  </div>
  <section class="hero">
    <p class="eyebrow">Talos HQ · Desktop Automation MCP Driver</p>
    <h1>Computer Use <em>Releases</em></h1>
    <p>Signed, checksum-verified desktop automation archives for macOS, Linux, and Windows,
    published with a <a href="{CATALOG_HREF}">manifest.json v1 Catalog</a> for lazy on-demand
    provisioning by <a href="{CLUD_URL}">clud</a> and <code>uv</code> scripts.</p>
  </section>
  <section class="card">
    <h2>Quick Download</h2>
    <div id="detected-chip" class="chip">Choose your platform below</div>
    <a id="primary-download" class="button" hidden href="#">
      <span class="label">Download</span>
      <span class="mono"></span>
    </a>
  </section>
  <section class="card">
    <h2>Use Lazily with clud</h2>
    <p><code>clud</code> downloads and SHA-256-verifies the right archive on first use — nothing is
    compiled or embedded in the <code>clud</code> binary:</p>
    <pre><code>clud computer-use status
clud computer-use install
clud tool run computer_use/ensure.py -- run -- doctor</code></pre>
  </section>
  <section class="card">
    <h2>All Verified Archives (v{version})</h2>
    <table>
      <thead><tr><th>Platform</th><th>Archive</th><th>Size</th><th>SHA-256</th></tr></thead>
      <tbody>
{table_body}
      </tbody>
    </table>
  </section>
  <section class="card">
    <h2>Machine-Readable Catalog</h2>
    <p>Published in <a href="https://github.com/zackees/manifest.json">zackees/manifest.json</a> v1 format:</p>
    <pre><code>{html.escape(ONLINE_URL)}</code></pre>
    <p>GitHub Release fallback asset:</p>
    <pre><code>{html.escape(INSTALL_CATALOG_URLS[1])}</code></pre>
  </section>
  <footer>
    <a href="{CLUD_URL}">clud.bot</a> &middot;
    <a href="{REPO_URL}">GitHub Repository</a> &middot;
    <a href="{CATALOG_HREF}">install/manifest.json</a>
  </footer>
</main>
<script>{DETECT_SCRIPT}</script>
</body>
</html>
"""


def try_fetch_prior_catalog(fetch_bytes=fetch) -> dict | None:
    for url in INSTALL_CATALOG_URLS:
        try:
            return json.loads(fetch_bytes(url).decode("utf-8"))
        except Exception:
            continue
    return None


def build_site(
    destination: Path,
    releases: list[dict] | None = None,
    fetch_bytes=fetch,
    verified_catalog: dict | None = None,
) -> dict:
    if releases is None:
        releases = published_releases(fetch_bytes=fetch_bytes)
    if verified_catalog is None:
        verified_catalog = try_fetch_prior_catalog(fetch_bytes=fetch_bytes)
    destination.mkdir(parents=True, exist_ok=True)
    catalog_path = destination / "install" / "manifest.json"
    catalog = write_catalog(
        catalog_path,
        releases,
        fetch_bytes=fetch_bytes,
        verified_catalog=verified_catalog,
    )
    (destination / "manifest.json").write_text(
        catalog_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    page = render_page(catalog)
    (destination / "index.html").write_text(page, encoding="utf-8")
    (destination / "install" / "index.html").write_text(page, encoding="utf-8")
    (destination / ".nojekyll").write_text("", encoding="utf-8")
    return catalog


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("site")
    result = build_site(out)
    print(f"built computer-use site for latest-stable={result['channels']['latest-stable']}")
