"""Print the worst register-to-register path of a nextpnr report. usage: python syn/worst.py report.json"""
import json
import sys

r = json.load(open(sys.argv[1]))
print({k: round(v["achieved"], 1) for k, v in r["fmax"].items()})
for p in r["critical_paths"]:
    if "async" in p["from"] or "async" in p["to"]:
        continue
    t = 0.0
    for s in p["path"]:
        t += s["delay"]
        print(f"{t:6.2f} {s['type']:8} {s['from'].get('cell', '')[:80]} -> {s['to'].get('cell', '')[:80]}")
