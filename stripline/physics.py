"""Recoil carbon and prompt background in front of eight silicon strips, four left and four right.

Every number here is either cited (source opened and read) or marked ASSUMED. Sources:
  [NIM]  I. Nakagawa et al., RHIC pC polarimeter paper, draft of 23 May 2008
         https://www4.rcf.bnl.gov/~cnipol/Documentations/Files/NIM_080523.pdf
  [AGS]  A. Poblaguev et al., "Polarimetry at the AGS", PoS(PSTP 2013)053, https://pos.sissa.it/182/053/pdf
  [EIC]  G. Atoian et al., arXiv:2510.10794, section VI.2
"""
from dataclasses import dataclass

import numpy as np

from .drive import NCH, frames

TS = 5.0                      # ns per ADC sample: 200 MS/s, ASSUMED (RHIC used 420 MS/s equivalent, [NIM])
ADC_PER_KEV = 1.0             # ASSUMED
PEDESTAL = 300.0              # ADC counts, ASSUMED
NOISE = 15.0                  # keV rms per sample, white, ASSUMED
FWHM = 40.0                   # ns, shaped pulse width [NIM]
DISTANCE = 180.0              # mm, target to silicon [NIM]
M_C = 11.178e6                # keV, carbon-12 nuclear mass (12 u minus 6 electron masses)
C = 299.792458                # mm/ns
T_LO, T_HI = 400.0, 900.0     # keV, recoil energy window used for polarisation [NIM], [AGS], [EIC]
T_MIN, T_MAX = 250.0, 2500.0  # keV, generated range, ASSUMED
T_SLOPE = 720.0               # keV, fall-off of the recoil spectrum, ASSUMED: exp(-B|t|) with |t| = 2MT
                              # and a forward slope B of 62 (GeV/c)^-2; the Coulomb term is left out
PROMPT_E = 200.0              # keV, scale of the prompt deposit above PROMPT_MIN, ASSUMED
PROMPT_MIN = 100.0            # keV, ASSUMED
PROMPT_DELAY = 0.6            # ns, light over 18 cm
PURITY = 0.4                  # good hits / all triggers, ASSUMED. [AGS] quotes about 0.5; this spectrum and
                              # threshold cap it at 0.44 with no prompt background at all.


@dataclass(frozen=True)
class Beam:
    name: str
    spacing: int              # samples between bunches
    pattern: str              # spin of successive bunches, repeated
    sigma: float              # bunch length, ns
    window: float             # half-width of the accepted time residual, ns

    @property
    def phase_len(self):
        return self.spacing * len(self.pattern)

    @property
    def spins(self):
        return np.array([1 if c == "+" else -1 for c in self.pattern])


# RHIC: 106 ns spacing, alternating spins, 1.5 ns bunches, +-15 ns window [NIM]. 106 ns is rounded to 21
# samples. EIC: "about 10 ns" [EIC]; bunch length and spin patterns are ASSUMED, the pattern is the point.
RHIC = Beam("RHIC 105 ns, +-", 21, "+-", 1.5, 15.0)
EIC_ALT = Beam("EIC 10 ns, +-", 2, "+-", 0.2, 5.0)
EIC_4 = Beam("EIC 10 ns, 4+ 4-", 2, "++++----", 0.2, 5.0)
EIC_16 = Beam("EIC 10 ns, 16+ 16-", 2, "+" * 16 + "-" * 16, 0.2, 5.0)
BEAMS = {"rhic": RHIC, "eic1": EIC_ALT, "eic4": EIC_4, "eic16": EIC_16}


def tof(t_kin):
    """ns for a carbon nucleus of `t_kin` keV over DISTANCE (non-relativistic: beta < 0.02)."""
    return DISTANCE / (C * np.sqrt(2 * np.asarray(t_kin) / M_C))


def deposit(t_kin):
    """Energy seen after the dead layer. Straight line through the two pairs quoted in [NIM] for
    40 ug/cm2: 400 keV arrives as 306 keV, 900 keV as 742 keV."""
    return 306.0 + (np.asarray(t_kin) - 400.0) * (742.0 - 306.0) / 500.0


def undeposit(e):
    return 400.0 + (np.asarray(e) - 306.0) * 500.0 / (742.0 - 306.0)


# Second-order shaper (t/2tau)^2 exp(2 - t/tau), unit height, peak at 2 tau; tau set by FWHM.
def _pulse_shape(u):
    u = np.maximum(u, 0.0)
    return (u / 2) ** 2 * np.exp(2 - u)


_u = np.linspace(0, 12, 120001)
TAU = FWHM / np.ptp(_u[_pulse_shape(_u) >= 0.5])
PULSE_LEN = 48                # samples; the tail is below 1e-5 of the peak after that


def pulse(t_ns):
    return _pulse_shape(np.asarray(t_ns) / TAU)


def carbon_energy(rng, n):
    u = rng.random(n)
    a, b = np.exp(-T_MIN / T_SLOPE), np.exp(-T_MAX / T_SLOPE)
    return -T_SLOPE * np.log(a - u * (a - b))


def prompt_energy(rng, n):
    return PROMPT_MIN + rng.exponential(PROMPT_E, n)


@dataclass
class Truth:
    """One row per particle."""
    ch: np.ndarray
    bunch: np.ndarray
    time: np.ndarray          # arrival at the silicon, ns after sample 0
    energy: np.ndarray        # deposit, keV
    t_kin: np.ndarray         # recoil energy; 0 for prompt background
    carbon: np.ndarray

    @staticmethod
    def concat(parts):
        return Truth(*(np.concatenate([getattr(p, f) for p in parts])
                       for f in ("ch", "bunch", "time", "energy", "t_kin", "carbon")))


class Generator:
    """Waveforms and truth for `rate` triggers per strip per second (carbon plus prompt, above `thr`)."""

    def __init__(self, beam, rate, asym, seed, thr=200.0, purity=PURITY):
        self.beam, self.asym = beam, asym
        self.rng = np.random.default_rng(seed)
        probe = np.random.default_rng(12345)
        tk, ep = carbon_energy(probe, 400_000), prompt_energy(probe, 400_000)
        above_c = np.mean(deposit(tk) >= thr)
        above_p = np.mean(ep >= thr)
        good = np.mean((tk >= T_LO) & (tk <= T_HI))
        # Choose the mixture so that good / triggers = purity.
        per_carbon = good / purity                       # triggers per generated carbon
        if per_carbon < above_c:
            raise ValueError("purity unreachable: carbon alone gives a lower one")
        triggers = rate * beam.spacing * TS * 1e-9       # per bunch per strip
        self.mu_c = triggers / per_carbon
        self.mu_p = self.mu_c * (per_carbon - above_c) / above_p
        self.next_bunch = 0
        self.side = np.where(np.arange(NCH) < NCH // 2, 1, -1)      # left +1, right -1
        self.carry = np.zeros((PULSE_LEN + 64, NCH))

    def chunk(self, bunches):
        """(adc, truth) for the next `bunches` crossings."""
        rng, beam = self.rng, self.beam
        k0 = self.next_bunch
        self.next_bunch += bunches
        ks = np.arange(k0, k0 + bunches)
        spin = beam.spins[ks % len(beam.spins)]
        mu = self.mu_c * (1 + self.asym * spin[:, None] * self.side[None, :])
        nc = rng.poisson(mu)
        np_ = rng.poisson(self.mu_p, nc.shape)
        bc, cc = np.nonzero(nc); m = nc[bc, cc]; bc, cc = np.repeat(bc, m), np.repeat(cc, m)
        bp, cp = np.nonzero(np_); m = np_[bp, cp]; bp, cp = np.repeat(bp, m), np.repeat(cp, m)
        tk = carbon_energy(rng, len(bc))
        flight = np.concatenate([tof(tk), np.full(len(bp), PROMPT_DELAY)])
        energy = np.concatenate([deposit(tk), prompt_energy(rng, len(bp))])
        bunch = np.concatenate([bc, bp]) + k0
        when = bunch * beam.spacing * TS + rng.normal(0, beam.sigma, len(bunch)) + flight
        truth = Truth(np.concatenate([cc, cp]), bunch, when, energy,
                      np.concatenate([tk, np.zeros(len(bp))]), np.arange(len(bunch)) < len(bc))

        n = bunches * beam.spacing
        start = k0 * beam.spacing
        wave = np.zeros((n + PULSE_LEN + 64, NCH))
        wave[:len(self.carry)] += self.carry[:len(wave)]
        first = np.ceil(when / TS).astype(int)
        idx = first[:, None] + np.arange(PULSE_LEN)[None, :]
        amp = energy[:, None] * ADC_PER_KEV * pulse(idx * TS - when[:, None])
        keep = idx >= start                              # a bunch-length fluctuation can precede sample 0
        np.add.at(wave, (idx[keep] - start, np.broadcast_to(truth.ch[:, None], idx.shape)[keep]), amp[keep])
        self.carry = wave[n:].copy()
        adc = wave[:n] + PEDESTAL + rng.normal(0, NOISE * ADC_PER_KEV, (n, NCH))
        return np.clip(np.rint(adc), 0, 4095).astype(np.uint16), truth


QUIET = 128                   # samples with run low: the histogram memories need 64 to clear


def stream(gen, clocks, truths, ready=None, drain=6000, size=200_000):
    """Yield frames for about `clocks` samples, appending each chunk's truth to `truths`.

    The first QUIET samples and the last `drain` samples run with the trigger gate closed. `ready(n0, n)`
    gives the output-ready bits for samples n0..n0+n-1; default always ready.
    """
    sp, done = gen.beam.spacing, 0
    total = int(np.ceil(clocks / sp))
    while done < total:
        b = min(size // sp, total - done)
        n0 = done * sp
        adc, tr = gen.chunk(b)
        truths.append(tr)
        n = np.arange(n0, n0 + len(adc))
        rdy = np.ones(len(adc), bool) if ready is None else ready(n0, len(adc))
        yield frames(adc, rdy, n >= QUIET)
        done += b
    # The generator falls silent: pedestal plus the tails already in flight.
    tail = np.full((drain, NCH), PEDESTAL) + gen.rng.normal(0, NOISE, (drain, NCH))
    tail[:len(gen.carry)] += gen.carry
    yield frames(np.clip(np.rint(tail), 0, 4095), np.ones(drain, bool), np.zeros(drain, bool))
