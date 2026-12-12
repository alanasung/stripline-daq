"""Write the measured tables of README.md from results/*.json. Usage: python -m stripline.readme [--check]"""
import json
import re
import sys

from . import physics as P
from .drive import ROOT
from .figures import TITLES


def load(name):
    return json.loads((ROOT / "results" / f"{name}.json").read_text())


def table(head, rows):
    return "\n".join("| " + " | ".join(r) + " |" for r in [head, ["---"] * len(head), *rows])


def pm(x, key="ratio"):
    return f"{x[key]:.3f} ± {x['err']:.3f}"


def mhz(o):
    if o["rate_at_limit"] is None:
        return "not resolved"
    rel = o["loss_per_MHz_err"] / o["loss_per_MHz"]
    v = o["rate_at_limit"] / 1e6
    return f"{v:.2f} ± {v * rel:.2f}"


def onset():
    rows = []
    for b, title in TITLES.items():
        o = load(f"rate_{b}")["onset"]
        rows.append([title] + [f"{100 * o[k]['loss_per_MHz']:.1f} ± {100 * o[k]['loss_per_MHz_err']:.1f}"
                               for k in ("le_walk/none", "le_walk/scalar", "le_walk/phase", "oracle/phase")]
                    + [mhz(o["le_walk/none"]), mhz(o["le_walk/phase"])])
    return table(["Beam", "raw, % per MHz", "scalar live time", "by spin phase", "by phase, no pile-up error",
                  "raw bias hits 1% at (MHz)", "corrected, 1% at (MHz)"], rows)


def formula():
    """Eq. 5.2 of the AGS paper with its own estimate k = 1 - rho/2, r in triggers per bunch per strip."""
    rows, k = [], 1 - P.PURITY / 2
    for p in load("rate_rhic")["points"]:
        r = p["rate"] * P.RHIC.spacing * P.TS * 1e-9
        rows.append([f"{p['rate'] / 1e6:g}", f"{r:.3f}", f"{(1 - 2 * k * r) / (1 - k * r):.3f}",
                     pm(p["le_walk/none"])])
    return table(["MHz per strip", "r per bunch", f"(1 - 2kr)/(1 - kr), k = {k:.2f}", "measured through the RTL"], rows)


def high_rate():
    rows = []
    for b, title in TITLES.items():
        p = next(p for p in load(f"rate_{b}")["points"] if p["rate"] == 2e6)
        rows.append([title] + [pm(p[k]) for k in ("le/none", "le_walk/none", "cfd/none", "le_walk/phase", "cfd/phase",
                                                 "oracle/phase")])
    return table(["Beam", "edge, raw", "edge + walk table, raw", "CFD, raw", "edge + walk, by phase", "CFD, by phase",
                  "true energy and time, by phase"], rows)


def timing():
    d = load("timing")
    names = {"le": "leading edge, one offset", "le_walk": "leading edge + walk table", "cfd": "constant fraction, one offset"}
    lo, hi = d["bins"][0], d["bins"][-1]
    rows = [[n, f"{lo[k]['median'] - hi[k]['median']:.1f}", f"{d[k]['sigma68_ns']:.2f}",
             f"{100 * d[k]['wrong_10ns_bunch']:.2f}%", f"{100 * d[k]['wrong_10ns_bunch_isolated']:.2f}%"]
            for k, n in names.items()]
    return table(["Timing", "walk, smallest to largest pulses (ns)", "spread in the 400–900 keV window (ns)",
                  "off by more than 5 ns", "same, isolated hits"], rows)


def buffers():
    rows, data = [], load("buffers")
    for beam in ("rhic", "eic16"):
        for link in dict.fromkeys(r["link"] for r in data):
            sel = {r["fifo_depth"]: r for r in data if r["beam"] == P.BEAMS[beam].name and r["link"] == link}
            rows.append([TITLES[beam], link] + [f"{100 * sel[d]['dropped'] / sel[d]['triggers']:.2f}%" for d in (4, 16, 64)]
                        + [pm(sel[4][k]) for k in ("le_walk/none", "le_walk/phase")])
    return table(["Beam", "Link", "lost, depth 4", "depth 16", "depth 64", "asymmetry at depth 4, raw", "by phase"], rows)


def pairs():
    rows = [[f"{r['gap_ns']}"] + [f"{100 * r[k]:.0f}%" for k in ("unseen", "flagged", "counted_in_tail", "two_hits")]
            for r in load("pulse_pairs")["rows"] if r["gap_ns"] in (20, 30, 35, 40, 50, 60, 70, 80, 100)]
    return table(["Gap (ns)", "merged unseen", "one hit, flagged", "one hit, second counted", "two hits"], rows)


def synthesis():
    rows = []
    for v in load("synthesis").values():
        c = v["cells"]
        rows.append([v["timing_mode"], str(v["fifo_depth"]), str(c["LUT4"]), str(c["TRELLIS_FF"]), str(c["CCU2C"]),
                     str(c.get("TRELLIS_DPR16X4", 0)), str(c.get("DP16KD", 0)),
                     " / ".join(f"{f:.0f}" for f in v["fmax_mhz"]), "yes" if v["meets_target"] else "no"])
    return table(["Timing logic", "FIFO depth", "LUT4", "FF", "carry (CCU2C)", "LUT RAM (DPR16X4)", "block RAM",
                  "fmax, 3 seeds (MHz)", "200 MHz met"], rows)


BLOCKS = dict(onset=onset, formula=formula, high_rate=high_rate, timing=timing, buffers=buffers, pairs=pairs,
              synthesis=synthesis)


def render(text):
    for name, fn in BLOCKS.items():
        pat = re.compile(rf"(<!-- {name} -->\n).*?(<!-- /{name} -->)", re.S)
        if not pat.search(text):
            raise SystemExit(f"README.md has no block '{name}'")
        text = pat.sub(lambda m: m[1] + fn() + "\n" + m[2], text)
    return text


if __name__ == "__main__":
    path = ROOT / "README.md"
    old = path.read_text()
    new = render(old)
    if "--check" in sys.argv:
        sys.exit("README tables are out of date: run `make readme`" if new != old else 0)
    path.write_text(new)
