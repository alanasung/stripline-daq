"""Regenerate results/*.json. Usage: python -m stripline.experiments NAME [NAME ...] (see `make results`).

Seeds are fixed here. The calibration run uses its own seed and is never part of a result.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import analysis as A, drive, physics as P
from .refmodel import WIN, Config

RESULTS = drive.ROOT / "results"
RATES = (2e5, 5e5, 1e6, 2e6, 4e6)
SEEDS = (101, 102, 103)
WORKERS = 2


def save(name, data):
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(data, indent=1) + "\n")


def combine(runs, key):
    """Inverse-variance mean of a ratio over seeds, with chi-square as a check on the errors."""
    v = np.array([r[key]["ratio"] for r in runs])
    w = 1 / np.array([r[key]["err"] for r in runs]) ** 2
    m = float((v * w).sum() / w.sum())
    return {"ratio": m, "err": float(w.sum() ** -0.5), "chi2": float((w * (v - m) ** 2).sum()),
            "n": len(v), "yield": float(np.mean([r[key]["yield"] for r in runs]))}


def _scan_job(args):
    beam, rate, seed, cal = args
    return A.asymmetry_run(P.BEAMS[beam], rate, seed, cal, good_hits=200_000, oracle=True)


def rate_scan(beam):
    """Asymmetry against trigger rate for one bunch structure."""
    cal = A.calibrate()
    jobs = [(beam, r, s, cal) for r in RATES for s in SEEDS]
    with ProcessPoolExecutor(WORKERS) as ex:
        runs = list(ex.map(_scan_job, jobs))
    points = []
    for rate in RATES:
        sel = [r for r in runs if r["rate"] == rate]
        keys = [k for k, v in sel[0].items() if isinstance(v, dict)]
        points.append({"rate": rate, "live_fraction": float(np.mean([r["live_fraction"] for r in sel])),
                       "dropped": sum(r["dropped"] for r in sel), "triggers": sum(r["triggers"] for r in sel),
                       **{k: combine(sel, k) for k in keys}})
    save(f"rate_{beam}", {"beam": P.BEAMS[beam].name, "pattern": P.BEAMS[beam].pattern,
                          "points": points, "onset": {k: onset(points, k) for k in keys}, "runs": runs})
    for p in points:
        print(beam, p["rate"], {k: round(p[k]["ratio"], 4) for k in keys}, flush=True)


def onset(points, key, limit=0.01, upto=1e6):
    """Fit ratio = r0 (1 - s * rate) up to `upto` and report the rate at which the loss reaches `limit`.

    r0 is the zero-rate value, so a constant timing error is kept apart from the rate effect.
    """
    use = [p for p in points if p["rate"] <= upto]
    x = np.array([p["rate"] for p in use])
    y = np.array([p[key]["ratio"] for p in use])
    e = np.array([p[key]["err"] for p in use])
    m = np.vstack([np.ones_like(x), x]).T / e[:, None]
    cov = np.linalg.inv(m.T @ m)
    a, b = cov @ m.T @ (y / e)
    slope, err = -b / a, float(np.sqrt(cov[1, 1])) / a
    return {"zero_rate": float(a), "zero_rate_err": float(np.sqrt(cov[0, 0])),
            "loss_per_MHz": float(slope * 1e6), "loss_per_MHz_err": err * 1e6,
            "rate_at_limit": float(limit / slope) if slope > 2 * err else None, "limit": limit}


def timing():
    """Time walk and resolution of isolated carbon hits, on data the calibration never saw."""
    cal = A.calibrate()
    beam, cfg, truths = P.RHIC, A.config(P.RHIC), []
    res = drive.run_cxx(P.stream(P.Generator(beam, 2e5, 0.0, 202), 8_000_000, truths), cfg)
    truth = P.Truth.concat(truths)
    m = A.match(res, truth, cfg)
    ok = (m >= 0) & (res.pile_up == 0)
    ok[ok] = truth.carbon[m[ok]]
    amp, true = res.amp[ok], truth.time[m[ok]]
    edges = [200, 225, 250, 275, 306, 350, 400, 450, 520, 600, 742, 900, 1200, 1600]
    out = {"bins": [], "cfd_failures": int((res.cf_ok[ok] == 0).sum()), "hits": int(ok.sum())}
    for lo, hi in zip(edges, edges[1:]):
        s = (amp >= lo) & (amp < hi)
        row = {"amp_lo": lo, "amp_hi": hi, "hits": int(s.sum())}
        for k in A.TIMINGS:
            d = (cal.time_ns(res, k)[ok] - true)[s]
            q = np.percentile(d, [15.87, 50, 84.13])
            row[k] = {"median": float(q[1]), "sigma": float((q[2] - q[0]) / 2)}
        out["bins"].append(row)
    win = (amp >= P.deposit(P.T_LO)) & (amp <= P.deposit(P.T_HI))
    # Hits with no other particle on the strip within 150 ns, to separate pile-up from the method itself.
    gap = np.full(len(truth.ch), np.inf)
    for ch in range(drive.NCH):
        idx = np.flatnonzero(truth.ch == ch)
        idx = idx[np.argsort(truth.time[idx])]
        step = np.diff(truth.time[idx], prepend=-np.inf, append=np.inf)
        gap[idx] = np.minimum(step[:-1], step[1:])
    alone = gap[m[ok]][win] > 150
    out["isolated_share"] = float(alone.mean())
    for k in A.TIMINGS:
        t = cal.time_ns(res, k)[ok][win]
        # Residual as the bunch finder sees it: flight time computed from the measured energy.
        d = t - P.tof(P.undeposit(amp[win])) - (true[win] - P.tof(truth.t_kin[m[ok]][win]))
        wrong = np.abs(d) > 5.0
        q = np.percentile(d, [15.87, 50, 84.13])
        out[k] = {"median_ns": float(q[1]), "sigma68_ns": float((q[2] - q[0]) / 2),
                  "wrong_10ns_bunch": float(wrong.mean()),
                  "wrong_10ns_bunch_isolated": float(wrong[alone].mean())}
    save("timing", out)
    print({k: out[k] for k in A.TIMINGS})


def pulse_pairs():
    """What becomes of two particles `dt` apart on one strip, as the RTL sees them."""
    rng = np.random.default_rng(301)
    cfg = Config(phase_len=4)
    gaps = [5, 10, 15, 20, 25, 30, 35, 40, 50, 60, 70, 80, 100, 120, 150, 200]
    per, slot = 400, 120                                   # pairs per strip and gap, samples per pair
    rows = []
    for gap in gaps:
        n = per * slot + P.QUIET
        wave = np.full((n, drive.NCH), P.PEDESTAL) + rng.normal(0, P.NOISE, (n, drive.NCH))
        idx = np.arange(n)
        for ch in range(drive.NCH):
            t1 = (P.QUIET + 10 + slot * np.arange(per)) * P.TS + rng.uniform(0, P.TS, per)
            e = P.deposit(rng.uniform(P.T_LO, P.T_HI, (per, 2)))
            for first, a in ((t1, e[:, 0]), (t1 + gap, e[:, 1])):
                i0 = np.ceil(first / P.TS).astype(int)
                for k in range(P.PULSE_LEN):
                    wave[i0 + k, ch] += a * P.pulse((i0 + k) * P.TS - first)
        adc = np.vstack([np.clip(np.rint(wave), 0, 4095), np.full((4000, drive.NCH), int(P.PEDESTAL))])
        run = (np.arange(len(adc)) >= P.QUIET) & (np.arange(len(adc)) < n)
        r = drive.run_cxx([drive.frames(adc, np.ones(len(adc)), run)], cfg)
        pair = (r.t - P.QUIET) // slot * drive.NCH + r.ch
        found = np.bincount(pair, minlength=per * drive.NCH)
        flagged = np.bincount(pair, r.pile_up, minlength=per * drive.NCH) > 0
        total = per * drive.NCH
        two = float(np.mean(found >= 2))
        flag = float(np.mean((found == 1) & flagged))
        tail = float(r.counters["tail"].sum()) / total
        rows.append({"gap_ns": gap, "two_hits": two, "flagged": flag, "counted_in_tail": tail,
                     "unseen": float(max(0.0, 1 - two - flag - tail))})
    save("pulse_pairs", {"pairs_per_point": per * drive.NCH, "window_ns": WIN * P.TS, "rows": rows})
    for row in rows:
        print(row)


def _link(kind, n):
    if kind == "free":
        return np.ones(len(n), bool)
    name, a, b = kind
    if name == "steady":                                  # one word every `a` clocks
        return n % a == 0
    return n % b >= a                                     # stalled for the first a of every b clocks


class Link:
    """Picklable ready pattern."""
    def __init__(self, kind):
        self.kind = kind

    def __call__(self, n0, n):
        return _link(self.kind, np.arange(n0, n0 + n))


LINKS = {"free": "free", "steady, 1 word / 12 clk": ("steady", 12, 0), "steady, 1 word / 16 clk": ("steady", 16, 0),
         "stall 2 us of every 20": ("stall", 400, 4000), "stall 10 us of every 100": ("stall", 2000, 20000)}


def _buffer_job(args):
    beam, link, aw, cal = args
    r = A.asymmetry_run(P.BEAMS[beam], 2e6, 401, cal, good_hits=200_000, fifo_aw=aw, ready=Link(LINKS[link]))
    return {"beam": beam, "link": link, **r}


def buffers():
    """Losses to back-pressure against FIFO depth, at 2 MHz per strip, on identical particles."""
    cal = A.calibrate()
    for aw in (2, 4, 6):
        drive._build(f"build/sim_{aw}")
    jobs = [(b, l, aw, cal) for b in ("rhic", "eic16") for l in LINKS for aw in (2, 4, 6)]
    with ProcessPoolExecutor(WORKERS) as ex:
        rows = list(ex.map(_buffer_job, jobs))
    save("buffers", rows)
    for r in rows:
        print(r["beam"], r["link"], r["fifo_depth"], round(r["dropped"] / r["triggers"], 4),
              round(r["le_walk/none"]["ratio"], 4), round(r["le_walk/scalar"]["ratio"], 4),
              round(r["le_walk/phase"]["ratio"], 4))


if __name__ == "__main__":
    for job in sys.argv[1:]:
        if job.startswith("rate_"):
            rate_scan(job[5:])
        else:
            {"timing": timing, "pulse_pairs": pulse_pairs, "buffers": buffers}[job]()
