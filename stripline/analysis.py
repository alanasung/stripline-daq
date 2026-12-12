"""From hit records to a left-right asymmetry, with and without the readout's own loss accounting."""
from dataclasses import dataclass

import numpy as np

from . import drive, physics as P
from .refmodel import Config

TIMINGS = ("le", "le_walk", "cfd")
CORRECTIONS = ("none", "scalar", "phase")


@dataclass(frozen=True)
class Calibration:
    """Pulse-to-timestamp delays, measured once on a low-rate run that is never used for results."""
    le_const: float
    cfd_const: float
    walk_amp: tuple           # amplitude bin centres
    walk_ns: tuple            # leading-edge delay in each

    def time_ns(self, res, method):
        """Arrival time of each hit. Constant-fraction failures fall back to the walk-corrected edge."""
        le = (res.t + res.le_off / 32.0) * P.TS
        walk = le - np.interp(res.amp, self.walk_amp, self.walk_ns)
        if method == "le":
            return le - self.le_const
        if method == "le_walk":
            return walk
        cf = (res.t + res.cf_off / 32.0) * P.TS - self.cfd_const
        return np.where(res.cf_ok == 1, cf, walk)


def config(beam, **kw):
    return Config(phase_len=beam.phase_len, **kw)


def match(res, truth, cfg):
    """Index of the truth particle behind each hit: the largest one on that strip near the trigger."""
    out = np.full(len(res.t), -1)
    for ch in range(drive.NCH):
        idx = np.flatnonzero((truth.ch == ch) & (truth.energy >= 0.5 * cfg.thr))
        idx = idx[np.argsort(truth.time[idx])]
        tt, ee = truth.time[idx], truth.energy[idx]
        h = np.flatnonzero(res.ch == ch)
        lo = np.searchsorted(tt, (res.t[h] - 6) * P.TS)
        hi = np.searchsorted(tt, (res.t[h] + 1) * P.TS)
        best, best_e = np.full(len(h), -1), np.zeros(len(h))
        for k in range(int((hi - lo).max(initial=0))):
            j = np.minimum(lo + k, len(tt) - 1)
            better = (lo + k < hi) & (ee[j] > best_e)
            best[better], best_e[better] = j[better], ee[j][better]
        out[h[best >= 0]] = idx[best[best >= 0]]
    return out


def calibrate(seed=990_001, rate=2e5, clocks=4_000_000):
    beam = P.RHIC
    cfg = config(beam)
    truths = []
    res = drive.run_cxx(P.stream(P.Generator(beam, rate, 0.0, seed), clocks, truths), cfg)
    truth = P.Truth.concat(truths)
    m = match(res, truth, cfg)
    ok = (m >= 0) & (res.pile_up == 0) & (res.cf_ok == 1)
    ok[ok] = truth.carbon[m[ok]]
    amp = res.amp[ok]
    le = (res.t + res.le_off / 32)[ok] * P.TS - truth.time[m[ok]]
    cf = (res.t + res.cf_off / 32)[ok] * P.TS - truth.time[m[ok]]
    # Constants are taken where the polarisation window is, so neither method is handicapped.
    win = (amp >= P.deposit(P.T_LO)) & (amp <= P.deposit(P.T_HI))
    edges = np.array([200, 215, 230, 250, 275, 300, 340, 380, 430, 500, 600, 750, 1000, 1400, 2200])
    which = np.digitize(amp, edges)
    mid = [float(np.mean(amp[which == i])) for i in range(1, len(edges))]
    ns = [float(np.median(le[which == i])) for i in range(1, len(edges))]
    return Calibration(float(np.median(le[win])), float(np.median(cf[win])), tuple(mid), tuple(ns))


def select(beam, time_ns, t_kin):
    """Assign each hit to the bunch its flight time points at. Returns (accepted, spin)."""
    flight = np.where(t_kin > 0, P.tof(np.maximum(t_kin, 1.0)), 0.0)
    spacing = beam.spacing * P.TS
    b = np.rint((time_ns - flight) / spacing).astype(np.int64)
    residual = time_ns - flight - b * spacing
    ok = (t_kin >= P.T_LO) & (t_kin <= P.T_HI) & (np.abs(residual) <= beam.window)
    return ok, beam.spins[b % len(beam.spins)]


def tally(ch, spin, weight, block, nblocks):
    """Weighted counts as (block, side, spin) with side 0 left, spin 0 up."""
    side = (ch >= drive.NCH // 2).astype(int)
    key = block * 4 + side * 2 + (spin < 0)
    return np.bincount(key, weight, minlength=4 * nblocks).reshape(nblocks, 2, 2)


def sqrt_asym(n):
    """Square-root formula, eq. 3.2 of [AGS]: luminosity and acceptance cancel exactly."""
    a = np.sqrt(n[..., 0, 0] * n[..., 1, 1])
    b = np.sqrt(n[..., 0, 1] * n[..., 1, 0])
    return (a - b) / (a + b)


def weights(res, beam, run_clocks, correction):
    """Inverse probability that a hit arriving then was recorded, from the RTL's own counters only."""
    if correction == "none":
        return np.ones(len(res.t))
    nph = beam.phase_len
    ph = res.t % nph
    n = np.arange(P.QUIET, run_clocks)
    open_clocks = np.bincount(n % nph, minlength=nph).astype(float)
    got = np.zeros((drive.NCH, nph))
    np.add.at(got, (res.ch, ph), 1)
    live, lost = res.live[:, :nph].astype(float), res.dropped[:, :nph].astype(float)
    if correction == "scalar":          # one live-time and one drop fraction per strip
        f = live.sum(1) / open_clocks.sum() * got.sum(1) / np.maximum(got.sum(1) + lost.sum(1), 1)
        return 1 / f[res.ch]
    f = live / open_clocks * np.where(got + lost > 0, got / np.maximum(got + lost, 1), 1)
    return 1 / f[res.ch, ph]


def jackknife(fn, *counts):
    """Value and error of fn(sum over blocks) by leaving one block out."""
    total = [c.sum(0) for c in counts]
    v = fn(*total)
    loo = np.array([fn(*[t - c[i] for t, c in zip(total, counts)]) for i in range(len(counts[0]))])
    k = len(loo)
    return float(v), float(np.sqrt((k - 1) / k * np.sum((loo - loo.mean(0)) ** 2)))


def ideal_counts(truth, beam, cfg, blocks, span):
    """What a perfect readout would have recorded: every particle above threshold, measured exactly."""
    t_kin = P.undeposit(truth.energy)
    ok, spin = select(beam, truth.time, t_kin)
    ok &= (truth.energy >= cfg.thr) & (truth.time > P.QUIET * P.TS)
    blk = np.clip((truth.time / P.TS / span * blocks).astype(int), 0, blocks - 1)
    return tally(truth.ch[ok], spin[ok], None, blk[ok], blocks)


def asymmetry_run(beam, rate, seed, cal, good_hits=120_000, asym=0.2, cfg=None, fifo_aw=4, ready=None,
                  blocks=24, max_clocks=24_000_000, oracle=False):
    """One full chain: particles, waveforms, RTL, selection. Ratios are to a perfect readout of the
    same particles, so most of the counting noise cancels."""
    cfg = cfg or config(beam)
    clocks = int(min(max_clocks, good_hits / (rate * P.PURITY * drive.NCH) / (P.TS * 1e-9)))
    truths = []
    gen = P.Generator(beam, rate, asym, seed, thr=cfg.thr)
    res = drive.run_cxx(P.stream(gen, clocks, truths, ready), cfg, fifo_aw)
    assert res.unstable == 0 and res.pending == 0
    c = res.counters
    assert np.array_equal(c["trig"], c["supp"] + c["drop"] + c["push"])
    truth = P.Truth.concat(truths)
    ideal = ideal_counts(truth, beam, cfg, blocks, clocks)
    a_ideal, e_ideal = jackknife(sqrt_asym, ideal)

    t_kin = P.undeposit(res.amp)
    blk = np.clip((res.t / clocks * blocks).astype(int), 0, blocks - 1)
    run_clocks = res.clocks - 6000
    out = {"beam": beam.name, "rate": rate, "seed": seed, "clocks": clocks, "ideal": a_ideal,
           "ideal_err": e_ideal, "ideal_hits": int(ideal.sum()), "fifo_depth": 1 << fifo_aw,
           "triggers": int(c["trig"].sum()), "dropped": int(c["drop"].sum()),
           "tail_seconds": int(c["tail"].sum()),
           "live_fraction": float(res.live.sum() / (drive.NCH * (run_clocks - P.QUIET)))}
    for method in TIMINGS:
        ok, spin = select(beam, cal.time_ns(res, method), t_kin)
        for corr in CORRECTIONS:
            w = weights(res, beam, run_clocks, corr)
            n = tally(res.ch[ok], spin[ok], w[ok], blk[ok], blocks)
            r, e = jackknife(lambda a, b: sqrt_asym(a) / sqrt_asym(b), n, ideal)
            out[f"{method}/{corr}"] = {"ratio": r, "err": e, "yield": float(n.sum() / ideal.sum())}
    if oracle:
        # Diagnosis only: keep the RTL's choice of which particles were recorded, but give each hit the
        # true time and energy of the particle behind it. What is left is loss the live time missed.
        m = match(res, truth, cfg)
        ok, spin = select(beam, truth.time[m], P.undeposit(truth.energy[m]))
        ok &= m >= 0
        w = weights(res, beam, run_clocks, "phase")
        n = tally(res.ch[ok], spin[ok], w[ok], blk[ok], blocks)
        r, e = jackknife(lambda a, b: sqrt_asym(a) / sqrt_asym(b), n, ideal)
        out["oracle/phase"] = {"ratio": r, "err": e, "yield": float(n.sum() / ideal.sum())}
    return out
