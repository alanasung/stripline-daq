"""Cases small enough to work out on paper, so the reference model is itself checked against something."""
import numpy as np
import pytest

from stripline import drive, refmodel
from stripline.refmodel import Config

CFG = Config(phase_len=8, gate_thr=60, thr=200, thr_lo=100, cfd_arm=80, pu_delta=80)
N, START = 6000, 200


def record(pulse, at=1000, channels=(0,), pedestal=300):
    adc = np.full((N, drive.NCH), pedestal)
    for ch in channels:
        adc[at:at + len(pulse), ch] += pulse
    run = np.arange(N) >= START
    return adc, run


def both(adc, run, cfg=CFG, ready=None, ch=0):
    ready = np.ones(len(adc), bool) if ready is None else ready
    r = drive.run_cxx([drive.frames(adc, ready, run)], cfg)
    return refmodel.channel(adc[:, ch], run, cfg)[0], r.hits(ch), r


def test_one_pulse_by_hand():
    # Sample:       0    1    2    3    4    5    6    7   8
    pulse = np.array([40, 120, 280, 400, 480, 440, 300, 150, 50])
    ref, rtl, _ = both(*record(pulse))
    # The first sample at or above 200 is number 2 (280), so t = 1002. Amplitude 480.
    # Leading edge: (200 - 120) / (280 - 120) = 1/2 of the way from 1001, offset -32 + 16 = -16.
    # y[n] = s[n] - 2 s[n-3]: 40 120 280 320 240 -120, so it crosses between samples 4 and 5,
    # 240 / 360 of the way: t + 2 + 2/3 -> 64 + floor(21.33) = 85.
    want = [(1002, 480, -16, 85, 1, 0, 0)]
    assert ref == want
    assert rtl == want


def test_second_particle_in_window_is_flagged_and_in_tail_is_counted():
    inside = np.array([300, 600, 400, 300, 500, 300, 150, 50])              # falls 300, rises 200
    ref, rtl, r = both(*record(inside))
    assert [h[-1] for h in ref] == [h[-1] for h in rtl] == [1]
    assert r.counters["tail"][0] == 0

    late = np.array([300, 600] + [400] * 8 + [250, 150, 150, 300, 150, 50])  # rises after sample 10
    ref, rtl, r = both(*record(late))
    assert len(ref) == len(rtl) == 1 and rtl[0][-1] == 0
    assert r.counters["tail"][0] == 1


def test_dead_clocks_are_exactly_the_busy_ones():
    pulse = np.array([300, 600, 300, 50])
    _, rtl, r = both(*record(pulse))
    assert len(rtl) == 1
    # Live up to and including the trigger sample; then 10 window samples and 1 that finds the signal low.
    assert r.live[0].sum() == (N - START) - 11
    assert r.live[1].sum() == N - START


def test_simultaneous_hits_come_out_by_channel():
    pulse = np.array([300, 600, 300, 50])
    _, _, r = both(*record(pulse, channels=(6, 1, 3)))
    assert r.ch.tolist() == [1, 3, 6]
    assert r.t.tolist() == [1000] * 3


def test_blocked_output_loses_hits_but_counts_them():
    adc = np.full((N, drive.NCH), 300)
    for k in range(60):
        adc[500 + 40 * k:504 + 40 * k, 2] += np.array([300, 600, 300, 50])
    run = np.arange(N) >= START
    ready = np.arange(N) > 4000                              # nothing leaves until all 60 hits are in
    _, rtl, r = both(adc, run, ready=ready, ch=2)
    # 16 in the FIFO, one at its head, one held by the merger, one in the output register.
    assert len(rtl) == 19
    assert [h[0] for h in rtl] == [500 + 40 * k for k in range(19)]
    assert r.counters["drop"][2] == 41 and r.dropped[2].sum() == 41


def test_pedestal_step_recovers():
    adc, run = record(np.array([0]))
    adc = np.vstack([adc, np.repeat(adc[-1:], 20000, 0)])
    run = np.arange(len(adc)) >= START
    adc[2000:, 0] += 150                                     # beyond the quiet band, below threshold
    adc[25000:25004, 0] += np.array([300, 600, 300, 50])
    ref, rtl, r = both(adc, run)
    assert r.relock_clocks > 0
    assert rtl == ref and len(rtl) == 1
    assert abs(rtl[0][1] - 600) <= 3


@pytest.mark.parametrize("num,den", [(0, 1), (1, 1), (7, 7), (1, 32), (31, 33), (4095, 12285), (8191, 8192)])
def test_fraction_is_floor_of_32_times_ratio(num, den):
    """The same serial algorithm as frac_div.v, against integer division."""
    rem, q = num, 0
    for _ in range(6):
        ge = rem >= den
        q = 2 * q + ge
        rem = 2 * (rem - den if ge else rem)
    assert q == 32 * num // den
