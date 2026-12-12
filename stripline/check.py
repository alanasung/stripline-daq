"""Scoreboard: compare a simulation against the reference and against conservation laws."""
import numpy as np

from . import refmodel


def verify(adc, run, cfg, res):
    """Raise AssertionError on the first disagreement. Returns a summary of what was exercised."""
    assert res.unstable == 0, "output changed while stalled"
    assert res.pending == 0, "hits left in the output at the end: recording too short to drain"
    order = list(zip(res.t.tolist(), res.ch.tolist()))
    assert order == sorted(order), "output not in (time, channel) order"
    assert len(set(order)) == len(order), "duplicated hit"

    seen = dict(hits=0, dropped=0, suppressed=0, tail=0, cfd_fail=0, pile_up=0, sat=0)
    for ch in range(adc.shape[1]):
        want, n, live = refmodel.channel(adc[:, ch], run, cfg)
        got = res.hits(ch)
        c = {k: int(v[ch]) for k, v in res.counters.items()}
        wanted = {h[0]: h for h in want}
        for h in got:
            assert wanted.get(h[0]) == h, f"ch {ch}: RTL {h}, reference {wanted.get(h[0])}"
        missing = [t for t in wanted if t not in {h[0] for h in got}]

        for k in ("trig", "supp", "tail"):
            assert c[k] == n[k], f"ch {ch}: counter {k} = {c[k]}, reference {n[k]}"
        # No hit is ever lost uncounted.
        assert c["drop"] == len(missing), f"ch {ch}: {len(missing)} hits missing, {c['drop']} reported"
        assert c["push"] == len(got)
        assert c["trig"] == c["supp"] + c["drop"] + c["push"]
        assert np.array_equal(res.live[ch], live), f"ch {ch}: live-time histogram"
        lost = np.bincount(np.array(missing, int) % cfg.phase_len, minlength=64)
        assert np.array_equal(res.dropped[ch], lost), f"ch {ch}: drop histogram"

        seen["hits"] += len(got)
        seen["dropped"] += len(missing)
        seen["suppressed"] += n["supp"]
        seen["tail"] += n["tail"]
        seen["cfd_fail"] += sum(1 - h[4] for h in got)
        seen["sat"] += sum(h[5] for h in got)
        seen["pile_up"] += sum(h[6] for h in got)
    return seen
