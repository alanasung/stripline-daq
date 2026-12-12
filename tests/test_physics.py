import numpy as np
import pytest

from stripline import analysis as A, physics as P


def test_flight_time_matches_relativistic_kinematics():
    for t in (400.0, 900.0):
        gamma = 1 + t / P.M_C
        beta = np.sqrt(1 - 1 / gamma**2)
        assert P.tof(t) == pytest.approx(P.DISTANCE / (beta * P.C), rel=1e-4)


def test_pulse_has_the_quoted_width():
    t = np.linspace(0, 300, 300001)
    h = P.pulse(t)
    assert h.max() == pytest.approx(1, abs=1e-6)
    above = t[h >= 0.5]
    assert above[-1] - above[0] == pytest.approx(P.FWHM, abs=0.01)
    assert P.pulse(P.PULSE_LEN * P.TS) < 1e-5


@pytest.mark.parametrize("beam", P.BEAMS.values(), ids=list(P.BEAMS))
def test_generator_rate_purity_and_asymmetry(beam):
    rate, asym, n = 5e6, 0.2, 300_000
    gen = P.Generator(beam, rate, asym, 11)
    _, tr = gen.chunk(n)
    seconds = n * beam.spacing * P.TS * 1e-9
    trig = tr.energy >= 200
    expect = rate * seconds * 8
    assert abs(trig.sum() - expect) < 5 * np.sqrt(expect)
    good = tr.carbon & (tr.t_kin >= P.T_LO) & (tr.t_kin <= P.T_HI)
    assert good.sum() / trig.sum() == pytest.approx(P.PURITY, abs=0.02)
    # True bunch number, so no timing enters: the injected asymmetry has to come back.
    spin = beam.spins[tr.bunch % len(beam.spins)]
    cnt = A.tally(tr.ch[good], spin[good], None, np.zeros(good.sum(), int), 1)[0]
    assert abs(A.sqrt_asym(cnt) - asym) < 5 / np.sqrt(good.sum())


def test_chunks_join_without_a_seam():
    """A pulse that straddles two chunks must look the same as in one piece."""
    def wave(sizes):
        g = P.Generator(P.EIC_ALT, 1e6, 0.0, 3)
        g.rng = np.random.default_rng(3)
        parts = []
        for s in sizes:
            adc, _ = g.chunk(s)
            parts.append(adc)
        return g, np.vstack(parts)
    old = P.NOISE
    P.NOISE = 0.0
    try:
        g, whole = wave([2000])
        assert whole.shape == (4000, 8)
        tail_before = g.carry.copy()
        g.mu_c = g.mu_p = 0.0                       # nothing new: the next chunk is only old tails
        nxt, _ = g.chunk(100)
        assert np.array_equal(nxt[:112], np.rint(tail_before + P.PEDESTAL)[:112].astype(np.uint16))
    finally:
        P.NOISE = old


def test_square_root_formula_cancels_luminosity_and_acceptance():
    a, lum_up, lum_dn, eff_l, eff_r = 0.013, 1.0, 1.7, 0.9, 0.4
    n = np.array([[lum_up * eff_l * (1 + a), lum_dn * eff_l * (1 - a)],
                  [lum_up * eff_r * (1 - a), lum_dn * eff_r * (1 + a)]])
    assert A.sqrt_asym(n) == pytest.approx(a, rel=1e-12)


def test_scalar_live_time_cannot_change_the_asymmetry():
    """One factor per detector arm drops out of the square-root formula, whatever its value."""
    n = np.array([[1100.0, 900.0], [870.0, 1130.0]])
    f = np.array([[1 / 0.8], [1 / 0.55]])
    assert A.sqrt_asym(n * f) == pytest.approx(A.sqrt_asym(n), rel=1e-12)


def test_phase_weights_recover_a_known_efficiency():
    beam = P.EIC_ALT                                # 4 phases
    clocks = P.QUIET + 40_000
    per = 10_000                                    # open clocks in each phase

    class R:
        pass
    r = R()
    r.live = np.zeros((8, 64)); r.dropped = np.zeros((8, 64))
    r.live[:, :4] = [per, per // 2, per // 4, per]
    r.ch = np.repeat(np.arange(8), 4)
    r.t = np.tile(np.arange(4), 8) + P.QUIET
    r.dropped[:, 3] = 1                             # one hit kept, one lost in phase 3
    w = A.weights(r, beam, clocks, "phase").reshape(8, 4)
    assert np.allclose(w, [1, 2, 4, 2])
