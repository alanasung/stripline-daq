"""Run a YoWASP tool without storing its compiled WebAssembly (about 180 MB per tool).

usage: python syn/nocache.py {yosys|nextpnr} args...
Costs ten to thirty seconds of recompilation per call; the disk this was written on was full.
"""
import os
import sys
import tempfile

import wasmtime

wasmtime.Module.serialize = lambda self: b""       # an empty cache entry is rejected and rebuilt

with tempfile.TemporaryDirectory() as d:
    os.environ["YOWASP_CACHE_DIR"] = d
    tool, args = sys.argv[1], sys.argv[2:]
    if tool == "yosys":
        from yowasp_yosys import run_yosys as run
    else:
        from yowasp_nextpnr_ecp5 import run_nextpnr_ecp5 as run
    code = run(args)
sys.exit(code)
