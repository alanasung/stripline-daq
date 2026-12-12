"""Randomised waveforms meant to break the logic, not to look like physics. One integer seed fixes all."""
import numpy as np

from .drive import NCH
from .refmodel import Config

WARMUP, DRAIN = 80, 4000


def random_config(rng):
    thr = int(rng.integers(60, 400))
    return Config(phase_len=int(rng.integers(4, 65)), gate_thr=int(rng.integers(20, 120)), thr=thr,
                  thr_lo=int(rng.integers(20, thr + 1)), amp_min=int(rng.choice([0, 0, thr + 5, thr + 60, 500])),
                  cfd_arm=int(rng.integers(5, 150)), pu_delta=int(rng.integers(20, 200)))


def random_case(seed, n=12000):
    """Return (adc, ready, run, cfg)."""
    rng = np.random.default_rng(seed)
    cfg = random_config(rng)
    ped = rng.integers(0, 900, NCH).astype(float)
    wave = np.zeros((n, NCH))
    t = np.arange(48)
    for ch in range(NCH):
        for _ in range(rng.poisson(n * 10 ** rng.uniform(-3.5, -1.2))):
            at, tau = int(rng.integers(0, n - 48)), rng.uniform(0.6, 5)
            wave[at:at + 48, ch] += rng.exponential(700) * (t / (2 * tau)) ** 2 * np.exp(2 - t / tau)
        if rng.random() < 0.3:                                  # pedestal jump, either sign
            wave[rng.integers(n // 4, n // 2):, ch] += rng.normal(0, 400)
        if rng.random() < 0.2:                                  # single-sample spikes
            wave[rng.integers(0, n, 40), ch] += rng.choice([-3000, 5000], 40)
    wave += rng.normal(0, rng.choice([0, 3, 15, 60]), wave.shape) + ped
    if rng.random() < 0.15:
        wave[:, int(rng.integers(NCH))] = rng.choice([0, 4095])  # dead or railed input
    wave[:WARMUP] = ped
    wave[n - 100:] = wave[n - 101]
    adc = np.clip(np.rint(wave), 0, 4095).astype(np.int64)
    # Let every channel return to its pedestal so no hit is still open when the recording ends.
    adc = np.vstack([adc, np.repeat(np.rint(ped)[None].astype(np.int64), 9000 + DRAIN, 0)])

    total = len(adc)
    run = np.zeros(total, bool)
    run[WARMUP:n] = True
    if rng.random() < 0.3:                                       # pause in the middle of the run
        a = int(rng.integers(WARMUP, n - 500))
        run[a:a + 400] = False
    style = rng.integers(4)
    if style == 0:
        ready = np.ones(total, bool)
    elif style == 1:
        ready = rng.random(total) < rng.choice([0.5, 0.05, 0.01])
    else:                                                        # long stalls
        ready = np.repeat(rng.random(total // 300 + 1) < 0.3, 300)[:total]
    ready[n + 4000:] = True
    return adc, ready, run, cfg
