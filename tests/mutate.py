"""Break the RTL on purpose, one line at a time, and require the scoreboard to notice.

A mutant that survives means a check that cannot fail. Run: python tests/mutate.py
Each mutant is compiled from a temporary copy of rtl/; the real sources are never touched.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from stripline import check, drive, stimulus  # noqa: E402

MUTANTS = [
    # (what breaks, file, original text, replacement)
    ("drop not counted", "strip_channel.v", "if (ev_drop) n_drop <= n_drop + 1'b1;", ""),
    ("drop filed under the wrong phase", "strip_channel.v", ".inc(ev_drop), .phase(r_ph)", ".inc(ev_drop), .phase(phase_m)"),
    ("full FIFO overwrites", "hit_fifo.v", "wire do_push = push && !full;", "wire do_push = push;"),
    ("live time ignores the trigger gate", "strip_channel.v", "(state == IDLE) && run_m && !above_prev", "(state == IDLE) && !above_prev"),
    ("window one sample short", "strip_channel.v", "(cnt == WIN - 1)", "(cnt == WIN - 2)"),
    ("channel re-arms without hysteresis", "strip_channel.v", "below_lo   <= s_now <  $signed({1'b0, thr_lo});", "below_lo   <= s_now <  $signed({1'b0, thr});"),
    ("pedestal learns from loud samples", "baseline.v", "wire                  quiet_enough = (hold == 0) && !loud;", "wire                  quiet_enough = (hold == 0);"),
    ("pedestal never relocks", "baseline.v", "learn <= quiet_enough || relocking;", "learn <= quiet_enough;"),
    ("pedestal wraps below zero", "baseline.v", "if (learn && !at_floor)", "if (learn)"),
    ("division rounds differently", "frac_div.v", "wire        ge   = !diff[W];", "wire        ge   = !diff[W] && (diff != 0);"),
    ("crossing search ignores arming", "strip_channel.v", "wire crossing = armed && pos_prev", "wire crossing = pos_prev"),
    ("crossing takes the last zero", "strip_channel.v", "if (!found) begin", "if (!found || crossing) begin"),
    ("pile-up in the tail not counted", "strip_channel.v", "if (ev_tail) n_tail <= n_tail + 1'b1;", ""),
    ("suppression limit off by one", "strip_channel.v", "r_amp >= amp_min;", "r_amp > amp_min;"),
    ("saturation flag only from the trigger", "strip_channel.v", "hit_sat <= sat || (hit_sat && (state != IDLE));", "hit_sat <= sat && (state == IDLE) || (hit_sat && (state != IDLE));"),
    ("merger breaks ties the wrong way", "time_merge.v", "before[h*N + g] <=  d[TS_W-1];", "before[h*N + g] <=  d[TS_W-1] || d == 0;"),
    ("merger prefers the younger hit", "time_merge.v", "before[g*N + h] <= !d[TS_W-1];", "before[g*N + h] <= d[TS_W-1];"),
    ("output changes while stalled", "time_merge.v", "default: if (!out_valid || out_ready) begin", "default: begin"),
    ("pile-up search compares with a stale maximum", "strip_channel.v", "(top_new ? dn_a : dn_b)", "dn_b"),
]
SEEDS = range(40)


def run_mutant(rtl, seed):
    """None if the scoreboard is satisfied, otherwise its complaint."""
    adc, ready, run, cfg = stimulus.random_case(seed)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as d:
        d = Path(d)
        (d / "in.bin").write_bytes(drive.frames(adc, ready, run).tobytes())
        names = ("phase_last", "gate_thr", "thr", "thr_lo", "amp_min", "cfd_arm", "pu_delta")
        subprocess.run(["vvp", "-n", str(rtl / "tb.vvp"), "+in=in.bin", "+out=out.txt",
                        *[f"+{n}={v}" for n, v in zip(names, cfg.argv())]],
                       cwd=d, check=True, capture_output=True)
        # Parsed outside the try: a truncated file is a broken experiment, not a caught mutant.
        result = drive.parse((d / "out.txt").read_text())
        try:
            check.verify(adc, run, cfg, result)
        except AssertionError as e:
            return str(e).splitlines()[0]
    return None


def main():
    (ROOT / "build").mkdir(exist_ok=True)
    survivors = 0
    for what, name, old, new in [("unmodified RTL", None, "", "")] + MUTANTS:
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as d:
            rtl = Path(d)
            for f in (ROOT / "rtl").glob("*.v"):
                shutil.copy(f, rtl)
            if name:
                text = (rtl / name).read_text()
                if text.count(old) != 1:
                    raise SystemExit(f"mutant '{what}' no longer applies: update tests/mutate.py")
                (rtl / name).write_text(text.replace(old, new))
            subprocess.run(["iverilog", "-g2005", "-o", str(rtl / "tb.vvp"), *map(str, rtl.glob("*.v")),
                            str(ROOT / "tb" / "tb_stripline.v")], check=True)
            seeds = SEEDS if name else range(6)
            caught = next(((s, m) for s in seeds if (m := run_mutant(rtl, s))), None)
        if name is None:
            if caught:
                raise SystemExit(f"unmodified RTL fails: {caught}")
            print("ok        unmodified RTL passes")
        elif caught:
            print(f"caught    {what}: seed {caught[0]}, {caught[1][:90]}", flush=True)
        else:
            survivors += 1
            print(f"SURVIVED  {what}", flush=True)
    print(f"{len(MUTANTS) - survivors} of {len(MUTANTS)} mutants caught")
    return survivors


if __name__ == "__main__":
    sys.exit(main() != 0)
