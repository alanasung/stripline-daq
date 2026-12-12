"""Summarise a nextpnr report: fmax, the worst path, and how many endpoints miss the target per module.

usage: python syn/worst.py report.json [target_MHz]
"""
import collections
import json
import re
import sys

r = json.load(open(sys.argv[1]))
limit = 1000 / float(sys.argv[2] if len(sys.argv) > 2 else 200)
print({k: round(v["achieved"], 1) for k, v in r["fmax"].items()})
for p in r["critical_paths"]:
    if "async" in p["from"] or "async" in p["to"]:
        continue
    route = sum(s["delay"] for s in p["path"] if s["type"] == "routing")
    total = sum(s["delay"] for s in p["path"])
    print(f"worst path {total:.2f} ns, {route:.2f} of it routing: "
          f"{p['path'][0]['from']['cell']} -> {p['path'][-1]['to']['cell']}")
late = collections.Counter()
for net in r.get("detailed_net_timings", []):
    for e in net["endpoints"]:
        if max(e["delay"]) > limit:
            late[re.sub(r"\[\d+\]", "[*]", re.sub(r"_(TRELLIS|LUT4|CCU2C|PFUMX|L6MUX).*", "", net["net"]))] += 1
for k, v in late.most_common(25):
    print(f"{v:5d} {k}")
