"""Archive pilot members' 2024 campaign pages from the Wayback Machine.

For each member, look up snapshots of their campaign domains taken between
the window dates, pick the latest snapshot of the home page and of each
issues/priorities page, download the original HTML (Wayback "id_" mode, no
toolbar), extract readable text, and write:

  archive/2024/<member>/<slug>.html   original bytes as served by Wayback
  archive/2024/<member>/<slug>.txt    extracted text used for promise quotes
  archive/2024/<member>/manifest.json URL, snapshot time, Wayback link, SHA-256

Anyone can re-download a Wayback link and compare its SHA-256 to the manifest.
"""
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
import os
CFG = json.loads((ROOT / "pipeline" / os.environ.get("MEMBERS_FILE", "pilot_members.json")).read_text())
GENERIC_PATHS = ["/", "/issues", "/issues/", "/priorities/", "/platform/", "/on-the-issues/", "/where-i-stand/", "/about/", "/meet-{last}/"]
OUT = ROOT / "archive" / "2024"
UA = {"User-Agent": "campaignpromise.org archiver (contact via github.com/cc5alive/campaignpromise)"}
ISSUE_RE = re.compile(r"issue|priorit|plan|polic|platform|agenda|vision|stand|record|accomplish|values|fight|position", re.I)
SKIP_RE = re.compile(r"\.(js|css|png|jpe?g|gif|svg|ico|pdf|xml|json|woff2?)(\?|$)|wp-json|/feed|/tag/|/category/|/page/\d|donate|secure|act\.|actblue|winred|/es/|privacy|terms|login|cart|shop|store", re.I)
MAX_PAGES = 12


def get(url, tries=5, timeout=60):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=timeout)
            if r.status_code == 200:
                return r
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(10 * (i + 1))
                continue
            return r
        except requests.RequestException:
            time.sleep(10 * (i + 1))
    return None


def norm(u):
    p = urlparse(u if "://" in u else "http://" + u)
    host = p.netloc.lower().removeprefix("www.").split(":")[0]
    path = re.sub(r"/+$", "", p.path) or "/"
    return host + path.lower()


def cdx(query, start, end, limit):
    url = ("https://web.archive.org/cdx/search/cdx?url=" + query +
           f"&from={start}&to={end}&output=json&filter=statuscode:200"
           f"&filter=mimetype:text/html&fl=timestamp,original&limit={limit}")
    r = get(url, tries=3, timeout=90)
    rows = []
    if r and r.status_code == 200:
        try:
            rows = r.json()[1:]
        except ValueError:
            rows = []
    if not rows:
        # Some captures carry no mimetype in the index; retry without that filter.
        r = get(url.replace("&filter=mimetype:text/html", ""), tries=3, timeout=90)
        if r and r.status_code == 200:
            try:
                rows = r.json()[1:]
            except ValueError:
                rows = []
    return rows


def snapshots(domain, start, end):
    rows = []
    for host in (domain, "www." + domain):
        rows += cdx(host + "/", start, end, 50)
        time.sleep(2)
        rows += cdx(host + "/*", start, end, 3000)
        time.sleep(2)
    latest = {}
    for ts, orig in rows:
        if SKIP_RE.search(orig) or "?" in orig:
            continue
        k = norm(orig)
        if k not in latest or ts > latest[k][0]:
            latest[k] = (ts, orig)
    return list(latest.items())


def nearest(url, start, end):
    """Latest snapshot at or before the window end, via the availability API."""
    r = get(f"https://archive.org/wayback/available?url={url}&timestamp={end}", tries=3, timeout=60)
    try:
        snap = r.json()["archived_snapshots"]["closest"]
    except Exception:
        return None
    ts = snap.get("timestamp", "")
    if snap.get("status") != "200" or not (start <= ts[:8] <= end):
        return None
    orig = re.sub(r"^https?://web\.archive\.org/web/\d+/", "", snap["url"])
    return (ts, orig)


def pick(snaps):
    home = [s for s in snaps if s[0].split("/", 1)[1] == ""]
    issues = [s for s in snaps if ISSUE_RE.search(s[0].split("/", 1)[1])]
    issues.sort(key=lambda s: (s[0].count("/"), s[0]))
    chosen = home[:1] + issues
    seen, out = set(), []
    for s in chosen:
        if s[0] not in seen:
            seen.add(s[0])
            out.append(s)
    return out[:MAX_PAGES]


def extract_text(html):
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "svg", "iframe", "form"]):
        t.decompose()
    for t in soup.select("nav, footer, header .menu, [aria-hidden=true]"):
        t.decompose()
    text = soup.get_text("\n")
    lines = [re.sub(r"[ \t ]+", " ", l).strip() for l in text.splitlines()]
    out, prev = [], None
    for l in lines:
        if l and l != prev:
            out.append(l)
        prev = l
    return "\n".join(out)


def slug(key):
    path = key.split("/", 1)[1]
    s = re.sub(r"[^a-z0-9]+", "-", path).strip("-")
    return s or "home"


def save_page(m, entry, key, ts, orig):
    wb = f"https://web.archive.org/web/{ts}id_/{orig}"
    r = get(wb)
    time.sleep(3)
    if not r or r.status_code != 200 or not r.content:
        entry["pages"].append({"original": orig, "timestamp": ts, "error": getattr(r, "status_code", "no response")})
        return
    folder = OUT / m["key"]
    folder.mkdir(parents=True, exist_ok=True)
    name = slug(key)
    (folder / f"{name}.html").write_bytes(r.content)
    txt = extract_text(r.content)
    (folder / f"{name}.txt").write_text(txt, encoding="utf-8")
    entry["pages"].append({
        "original": orig, "timestamp": ts,
        "wayback": f"https://web.archive.org/web/{ts}/{orig}",
        "wayback_raw": wb,
        "file": f"archive/2024/{m['key']}/{name}.html",
        "text_file": f"archive/2024/{m['key']}/{name}.txt",
        "bytes": len(r.content),
        "sha256_html": hashlib.sha256(r.content).hexdigest(),
        "sha256_text": hashlib.sha256(txt.encode("utf-8")).hexdigest(),
    })


def main():
    import sys
    only = sys.argv[1] if len(sys.argv) > 1 else None
    start, end = CFG["window"]["from"], CFG["window"]["to"]
    for m in CFG["members"]:
        if only and m["key"] != only:
            continue
        entry = {"name": m["name"], "domains_tried": m["domains"], "pages": []}
        for d in m["domains"]:
            snaps = snapshots(d, start, end)
            entry.setdefault("snapshots_found", {})[d] = len(snaps)
            time.sleep(3)
            if not snaps:
                continue
            for key, (ts, orig) in pick(snaps):
                save_page(m, entry, key, ts, orig)
            if entry["pages"]:
                break  # first domain with snapshots wins
        # Snapshots found by hand in the CDX index (data/probe/) when the automatic search misses them.
        for ts, orig in m.get("fixed_snapshots", []):
            if len(entry["pages"]) < MAX_PAGES:
                save_page(m, entry, norm(orig), ts, orig)
        have = {norm(p["original"]) for p in entry["pages"] if "error" not in p}
        seeds = list(m.get("seed_urls", []))
        for d in m["domains"]:
            for gp in GENERIC_PATHS:
                seeds.append(d + gp.replace("{last}", m.get("last", "").lower()))
        for seed in seeds:
            if norm(seed) in have or len(entry["pages"]) >= MAX_PAGES:
                continue
            hit = nearest(seed, start, end)
            time.sleep(2)
            if not hit or norm(hit[1]) in have:
                continue
            ts, orig = hit
            have.add(norm(orig))
            save_page(m, entry, norm(orig), ts, orig)
        entry["generated_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        entry["window"] = CFG["window"]
        folder = OUT / m["key"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
        print(m["key"], entry.get("snapshots_found", {}), len(entry["pages"]), "pages", flush=True)


if __name__ == "__main__":
    main()
