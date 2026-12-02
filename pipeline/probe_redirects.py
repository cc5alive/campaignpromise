"""For domains whose 2024 Wayback captures are redirects, record where they point."""
import json, sys, time
import requests
s = requests.Session()
s.headers["User-Agent"] = "campaignpromise.org research (github.com/cc5alive/campaignpromise)"
out = {}
for d in json.load(open(sys.argv[1])):
    url = ("https://web.archive.org/cdx/search/cdx?url=" + d +
           "/&from=2024&to=20241105&output=json&fl=timestamp,statuscode,original&filter=statuscode:30.")
    try:
        rows = s.get(url, timeout=60).json()[1:]
    except Exception as e:
        out[d] = f"cdx error {e}"; continue
    res = []
    for ts, st, orig in rows[-3:]:
        try:
            r = s.get(f"https://web.archive.org/web/{ts}id_/{orig}", allow_redirects=False, timeout=60)
            res.append([ts, st, r.status_code, r.headers.get("location") or r.headers.get("x-archive-orig-location")])
        except Exception as e:
            res.append([ts, st, "err", str(e)])
        time.sleep(2)
    out[d] = res
    print(d, res, flush=True)
json.dump(out, open(sys.argv[2], "w"), indent=1)
