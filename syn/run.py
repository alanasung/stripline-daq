"""Synthesise and place and route design variants for a Lattice ECP5-45, speed grade 8.

usage: python syn/run.py [variant ...]     results go to results/synthesis.json
Nothing here has been loaded into a device: these are the tools' post-route estimates.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = 200                      # MHz, the sample clock
SEEDS = (1, 2, 3)
VARIANTS = {                      # name: (TMODE, FIFO_AW)
    "le16": (0, 4), "cfd16": (1, 4), "cfd4": (1, 2), "cfd64": (1, 6),
}


def tool(*args):
    subprocess.run([sys.executable, str(ROOT / "syn" / "nocache.py"), *args], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def variant(name):
    tmode, aw = VARIANTS[name]
    rtl = " ".join(str(p.relative_to(ROOT)) for p in sorted((ROOT / "rtl").glob("*.v")))
    net, stat, rep = f"build/{name}.json", f"build/{name}.stat", f"build/{name}.report"
    tool("yosys", "-q", "-p", f"read_verilog {rtl} syn/pnr_top.v; chparam -set TMODE {tmode} -set FIFO_AW {aw} pnr_top; "
         f"hierarchy -top pnr_top; rename -top pnr_top; synth_ecp5 -abc9 -top pnr_top -json {net}; tee -o {stat} stat")
    cells = {m[2]: int(m[1]) for m in re.finditer(r"^\s*(\d+)\s+(LUT4|TRELLIS_FF|CCU2C|DP16KD|TRELLIS_DPR16X4)\s*$",
                                                (ROOT / stat).read_text(), re.M)}
    fmax, used = [], {}
    for seed in SEEDS:
        tool("nextpnr", "--45k", "--package", "CABGA381", "--speed", "8", "--json", net, "--freq", str(TARGET),
             "--seed", str(seed), "--timing-allow-fail", "--threads", "1", "--report", rep, "-q")
        r = json.loads((ROOT / rep).read_text())
        fmax.append(round(min(v["achieved"] for v in r["fmax"].values()), 1))
        used = {k: r["utilization"][k]["used"] for k in ("TRELLIS_COMB", "TRELLIS_FF", "DP16KD")}
        print(name, "seed", seed, fmax[-1], "MHz", used, flush=True)
    (ROOT / net).unlink()
    return {"timing_mode": ["leading edge", "constant fraction"][tmode], "fifo_depth": 1 << aw, "cells": cells,
            "placed": used, "fmax_mhz": fmax, "target_mhz": TARGET, "meets_target": min(fmax) >= TARGET}


if __name__ == "__main__":
    (ROOT / "build").mkdir(exist_ok=True)
    path = ROOT / "results" / "synthesis.json"
    path.parent.mkdir(exist_ok=True)
    out = json.loads(path.read_text()) if path.exists() else {}
    for v in sys.argv[1:] or VARIANTS:
        out[v] = variant(v)
        path.write_text(json.dumps(out, indent=1) + "\n")
