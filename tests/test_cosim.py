"""Randomised co-simulation with fixed seeds. To replay one: stimulus.random_case(seed)."""
import collections

import pytest

from stripline import check, drive, physics as P, refmodel, stimulus

SEEDS = range(60)
_seen = collections.Counter()


@pytest.mark.parametrize("seed", SEEDS)
def test_rtl_matches_reference(seed):
    adc, ready, run, cfg = stimulus.random_case(seed)
    res = drive.run_cxx([drive.frames(adc, ready, run)], cfg)
    _seen.update(check.verify(adc, run, cfg, res))
    _seen["relock"] += res.relock_clocks > 0
    _seen["cases"] += 1


def test_the_seeds_reached_every_corner():
    """Agreement about things that never happened would mean nothing."""
    if _seen["cases"] < len(SEEDS):
        pytest.skip("needs the whole seed set")
    for what in ("hits", "dropped", "suppressed", "tail", "cfd_fail", "pile_up", "sat"):
        assert _seen[what] > 100, (what, dict(_seen))
    assert _seen["relock"] > 5


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_icarus_and_compiled_model_agree_cycle_for_cycle(seed):
    adc, ready, run, cfg = stimulus.random_case(seed)
    w = drive.frames(adc, ready, run)
    assert drive.run_icarus(w, cfg).text == drive.run_cxx([w], cfg).text


@pytest.mark.parametrize("aw", [2, 6])
def test_other_fifo_depths(aw):
    for seed in (1, 3, 7):
        adc, ready, run, cfg = stimulus.random_case(seed)
        check.verify(adc, run, cfg, drive.run_cxx([drive.frames(adc, ready, run)], cfg, aw))


def test_physics_waveforms_match_too():
    import numpy as np
    gen = P.Generator(P.RHIC, 4e6, 0.2, 7)
    words = np.vstack(list(P.stream(gen, 60_000, [])))
    cfg = refmodel.Config(phase_len=P.RHIC.phase_len)
    res = drive.run_cxx([words], cfg)
    seen = check.verify(words[:, :8].astype(np.int64), (words[:, 8] >> 1) & 1, cfg, res)
    assert seen["hits"] > 3000 and seen["pile_up"] > 50


@pytest.mark.parametrize("tmode", [0, 1])
def test_single_method_builds_match_the_combined_one(tmode):
    """Synthesis uses builds with one timing method; everything else here runs the one with both."""
    adc, ready, run, cfg = stimulus.random_case(2)
    w = drive.frames(adc, ready, run)
    both, one = drive.run_icarus(w, cfg), drive.run_icarus(w, cfg, tmode=tmode)
    assert len(both.t) > 100
    for field in ("cycle", "ch", "t", "amp", "sat", "pile_up", "live", "dropped"):
        assert (getattr(both, field) == getattr(one, field)).all(), field
    assert (one.le_off == (both.le_off if tmode == 0 else 0)).all()
    assert (one.cf_off == (both.cf_off if tmode == 1 else 0)).all()
    assert (one.cf_ok == (both.cf_ok if tmode == 1 else 0)).all()
