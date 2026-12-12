"""Run recorded or generated waveforms through the RTL, in Icarus or in the Yosys-compiled C++ model."""
import os
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
NCH = 8
COUNTERS = ("trig", "supp", "drop", "push", "tail")


def frames(adc, ready, run):
    """adc: (samples, NCH) integers. Returns the 16-bit words both benches read."""
    out = np.empty((len(adc), NCH + 1), "<u2")
    out[:, :NCH] = adc
    out[:, NCH] = np.asarray(ready, np.uint16) | (np.asarray(run, np.uint16) << 1)
    return out


@dataclass
class Result:
    cycle: np.ndarray
    ch: np.ndarray
    t: np.ndarray
    amp: np.ndarray
    le_off: np.ndarray
    cf_off: np.ndarray
    cf_ok: np.ndarray
    sat: np.ndarray
    pile_up: np.ndarray
    counters: dict = field(default_factory=dict)      # name -> array over channels
    live: np.ndarray = None                           # (NCH, 64)
    dropped: np.ndarray = None                        # (NCH, 64), by phase of the trigger
    clocks: int = 0
    relock_clocks: int = 0
    unstable: int = 0                                 # stalled output changed: must be zero
    pending: int = 0                                  # output still valid at the end: must be zero
    text: str = ""

    def hits(self, ch):
        m = self.ch == ch
        cols = (self.t, self.amp, self.le_off, self.cf_off, self.cf_ok, self.sat, self.pile_up)
        return [tuple(int(v) for v in row) for row in zip(*(c[m] for c in cols))]


def _signed11(v):
    return ((v + 1024) & 2047) - 1024


def parse(text):
    cyc, words = [], []
    counters = {name: np.zeros(NCH, np.int64) for name in COUNTERS}
    hist = np.zeros((2, NCH, 64), np.int64)
    end = None
    for line in text.splitlines():
        f = line.split()
        if f[0] == "H":
            if len(f) != 3 or len(f[2]) != 18:
                raise RuntimeError(f"damaged output line (disk full?): {line!r}")
            cyc.append(int(f[1]))
            words.append(f[2])
        elif f[0] == "C":
            counters[COUNTERS[int(f[2])]][int(f[1])] = int(f[3])
        elif f[0] == "P":
            hist[int(f[2]) - 5, int(f[1]), int(f[3])] = int(f[4])
        elif f[0] == "E":
            end = [int(v) for v in f[1:]]
    if end is None:
        raise RuntimeError("simulation ended early:\n" + text[-500:])
    # {ch[3], t[32], amp[12], le[11], cf[11], ok, sat, pu} = 72 bits
    hi = np.array([int(w[:-12], 16) for w in words], np.int64)       # top 24 bits
    lo = np.array([int(w[-12:], 16) for w in words], np.int64)       # low 48 bits
    return Result(
        cycle=np.array(cyc, np.int64), ch=hi >> 21,
        t=((hi & 0x1FFFFF) << 11) | (lo >> 37), amp=(lo >> 25) & 0xFFF,
        le_off=_signed11((lo >> 14) & 0x7FF), cf_off=_signed11((lo >> 3) & 0x7FF),
        cf_ok=(lo >> 2) & 1, sat=(lo >> 1) & 1, pile_up=lo & 1,
        counters=counters, live=hist[0], dropped=hist[1],
        clocks=end[0], relock_clocks=end[1], unstable=end[2], pending=end[3], text=text)


def _build(target):
    subprocess.run(["make", "-s", target, f"PY={sys.executable}"], cwd=ROOT, check=True)
    return ROOT / target


def run_icarus(words, cfg, fifo_aw=4, tmode=2):
    exe = _build(f"build/tb_{fifo_aw}.vvp" if tmode == 2 else f"build/tbmode{tmode}.vvp")
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as d:
        (Path(d) / "in.bin").write_bytes(words.tobytes())
        names = ("phase_last", "gate_thr", "thr", "thr_lo", "amp_min", "cfd_arm", "pu_delta")
        args = [f"+{n}={v}" for n, v in zip(names, cfg.argv())]
        p = subprocess.run(["vvp", "-n", str(exe), "+in=in.bin", "+out=out.txt", *args], cwd=d,
                           capture_output=True, text=True)
        out = Path(d) / "out.txt"
        if p.returncode or not out.exists():
            raise RuntimeError(p.stdout + p.stderr)
        return parse(out.read_text())


def run_cxx(chunks, cfg, fifo_aw=4):
    """`chunks` is an iterable of arrays from `frames`; they are streamed, never stored."""
    exe = _build(f"build/sim_{fifo_aw}")
    p = subprocess.Popen([str(exe), *map(str, cfg.argv())], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    out = []
    reader = threading.Thread(target=lambda: out.append(p.stdout.read()))
    reader.start()
    for c in chunks:
        p.stdin.write(c.tobytes())
    p.stdin.close()
    reader.join()
    if p.wait():
        raise RuntimeError("compiled model failed")
    return parse(out[0].decode())
