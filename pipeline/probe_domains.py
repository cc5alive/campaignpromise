"""Probe candidate campaign domains in the Wayback Machine CDX index.

For each candidate, count captures of the home page by year and status,
so a member's real campaign domain can be picked from evidence.
"""
import json, sys, time
from collections import Counter
import requests

CANDS = json.load(open(sys.argv[1]))
out = {}
s = requests.Session()
s.headers["User-Agent"] = "campaignpromise.org research (github.com/cc5alive/campaignpromise)"
for member, domains in CANDS.items():
    out[member] = {}
    for d in domains:
        url = ("https://web.archive.org/cdx/search/cdx?url=" + d +
               "/&from=2019&to=2026&output=json&fl=timestamp,statuscode,original&limit=2000")
        rows = None
        for attempt in range(4):
            try:
                r = s.get(url, timeout=60)
                if r.status_code == 200:
                    rows = r.json()[1:] if r.text.strip() else []
                    break
            except Exception as e:
                pass
            time.sleep(5 * (attempt + 1))
        if rows is None:
            out[member][d] = "error"
            continue
        c = Counter(f"{t[:4]}:{st}" for t, st, _ in rows)
        latest = [r for r in rows if r[0][:8] <= "20241105" and r[1] == "200"]
        out[member][d] = {"counts": dict(sorted(c.items())),
                          "latest_200_before_election": latest[-1][0] if latest else None,
                          "sample": rows[-1] if rows else None}
        print(member, d, dict(c), flush=True)
        time.sleep(1.5)
json.dump(out, open(sys.argv[2], "w"), indent=1)
