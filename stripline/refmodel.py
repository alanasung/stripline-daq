"""Bit-exact reference for one strip channel, written from the specification and not from the RTL.

The RTL is a pipelined state machine that sees one sample at a time. This model is handed the whole
recording: it first computes the pedestal-subtracted trace, then walks from trigger to trigger slicing
the trace. The two share no structure, so a mistake has to be made twice to go unnoticed.

It knows nothing about FIFO depth, merging or back-pressure. Which hits are lost there depends on
cycle-level timing, and the scoreboard in `check.py` tests that part by conservation instead.
"""
from dataclasses import dataclass

import numpy as np

BF, K, HOLD, RELOCK = 12, 10, 8, 4096
WIN, CFD_D, PRE = 10, 3, 4


@dataclass(frozen=True)
class Config:
    phase_len: int = 4        # samples in one spin-pattern period
    gate_thr: int = 60        # quiet band of the pedestal tracker
    thr: int = 200            # trigger threshold
    thr_lo: int = 100         # re-arm threshold
    amp_min: int = 0          # hits with a smaller peak are suppressed
    cfd_arm: int = 135        # constant-fraction signal needed before a zero crossing counts: 4 sigma of
                              # s[n] - 2 s[n-3] at 15 counts of noise (at 2.4 sigma, noise ahead of 1% of
                              # the pulses armed the search and faked a crossing)
    pu_delta: int = 80        # dip and rise that count as a second particle

    def argv(self):
        return [self.phase_len - 1, self.gate_thr, self.thr, self.thr_lo, self.amp_min,
                self.cfd_arm, self.pu_delta]


def pedestal_subtract(adc, gate_thr):
    """Trace s[n] = adc[n] - floor(baseline), with the baseline learning only from quiet stretches."""
    x = [int(v) for v in adc]
    s = [0] * len(x)
    base, base_prev, err_prev = x[0] << BF, 1 << BF, 0
    last_loud = -10**9
    stuck, learn = 0, False
    for n in range(1, len(x)):
        s[n] = x[n] - (base >> BF)
        err = (x[n] << BF) - base
        # The decision available now was taken on the sample three back.
        if n >= 3 and abs(s[n - 3]) >= gate_thr:
            last_loud = n - 3
        quiet = (n - 3) - last_loud > HOLD
        was = base
        if learn:
            if err_prev >= 0 or base_prev >= 1 << BF:     # no more steps down once below one count
                base += err_prev >> K
        base_prev = was
        learn = quiet or stuck >= RELOCK                  # takes effect on the next sample
        stuck = 0 if quiet else min(RELOCK, stuck + 1)
        err_prev = err
    return np.array(s, dtype=np.int64)


def second_particles(trace, delta):
    """Positions where the trace has dropped by `delta` from a local maximum and risen by `delta` again."""
    out, extreme, rising = [], trace[0], True
    for i, v in enumerate(trace[1:], 1):
        if rising and extreme - v >= delta:
            rising, extreme = False, v
        elif not rising and v - extreme >= delta:
            out.append(i)
            rising, extreme = True, v
        else:
            extreme = max(extreme, v) if rising else min(extreme, v)
    return out


def channel(adc, run, cfg):
    """Return (hits, counters, live) for one strip.

    hits: list of (t, amplitude, le_off, cf_off, cf_ok, sat, pile_up), offsets in 1/32 sample from t.
    """
    s = pedestal_subtract(adc, cfg.gate_thr)
    n = len(s)
    run = np.asarray(run, bool)
    below_before = np.concatenate([[True], s[:-1] < cfg.thr])
    armed_if_idle = run & below_before
    starts = np.flatnonzero(armed_if_idle & (s >= cfg.thr))
    low = np.flatnonzero(s < cfg.thr_lo)
    full = np.asarray(adc) == 4095
    full[0] = False
    y = s - 2 * np.concatenate([np.zeros(CFD_D, np.int64), s[:-CFD_D]])

    hits, n_supp, n_tail = [], 0, 0
    live = np.zeros(64, np.int64)
    idle_from = 0
    while True:
        k = np.searchsorted(starts, idle_from)
        t = int(starts[k]) if k < len(starts) else n - 1
        free = np.arange(idle_from, t + 1)
        np.add.at(live, free[armed_if_idle[free]] % cfg.phase_len, 1)
        if k >= len(starts):
            break
        end = t + WIN
        k = np.searchsorted(low, end + 1)
        if k >= len(low):
            raise ValueError("recording ends inside a hit: append quiet samples")
        rearm = int(low[k])

        a, b = int(s[t - 1]), int(s[t])
        le_off = 32 * (cfg.thr - a) // (b - a) - 32

        ys = [int(v) for v in y[t - PRE:end - PRE + 1]]
        cf_off, cf_ok = 0, 0
        for j in range(1, len(ys)):
            if ys[j - 1] > 0 >= ys[j] and max(ys[:j]) >= cfg.cfd_arm:
                cf_off = 32 * (j - 1 - PRE) + 32 * ys[j - 1] // (ys[j - 1] - ys[j])
                cf_ok = 1
                break

        extra = second_particles([int(v) for v in s[t:rearm + 1]], cfg.pu_delta)
        in_window = [e for e in extra if e <= WIN]
        n_tail += len(extra) - len(in_window)
        amp = int(s[t:end + 1].max())
        if amp >= cfg.amp_min:
            hits.append((t, amp, le_off, cf_off, cf_ok, int(full[t:end + 1].any()), int(bool(in_window))))
        else:
            n_supp += 1
        idle_from = rearm + 1
    return hits, {"trig": len(hits) + n_supp, "supp": n_supp, "tail": n_tail}, live
