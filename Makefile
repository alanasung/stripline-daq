PY      ?= .venv/bin/python
YOSYS   ?= $(PY) syn/nocache.py yosys
FIFO_AW ?= 4
RTL     := $(wildcard rtl/*.v)
CXXINC  := $(shell $(PY) -c "import yowasp_yosys,os;print(os.path.join(os.path.dirname(yowasp_yosys.__file__),'share/include/backends/cxxrtl/runtime'))")

build/tb_%.vvp: $(RTL) tb/tb_stripline.v
	@mkdir -p build
	iverilog -g2005 -Wall -Ptb_stripline.FIFO_AW=$* -o $@ $^

build/tbmode%.vvp: $(RTL) tb/tb_stripline.v
	@mkdir -p build
	iverilog -g2005 -Wall -Ptb_stripline.TMODE=$* -o $@ $^

build/sim_%: $(RTL) sim/cxxrtl_main.cc
	@mkdir -p build/cxx_$*
	$(YOSYS) -q -p "read_verilog $(RTL); chparam -set FIFO_AW $* stripline; hierarchy -top stripline; rename -top stripline; proc; flatten; write_cxxrtl build/cxx_$*/stripline_cxxrtl.h"
	$(CXX) -std=c++17 -O3 -DNDEBUG -w -I$(CXXINC) -Ibuild/cxx_$* -o $@ sim/cxxrtl_main.cc

.PHONY: lint test mutants results syn figures readme clean
lint:
	iverilog -g2005 -Wall -o /dev/null $(RTL) syn/pnr_top.v 2>&1 | tee build-lint.log; test ! -s build-lint.log; rm -f build-lint.log

test: build/sim_2 build/sim_4 build/sim_6 build/tb_4.vvp
	$(PY) -m pytest -q tests

# Break the RTL one line at a time and require the tests to notice.
mutants:
	$(PY) tests/mutate.py

results: build/sim_2 build/sim_4 build/sim_6
	$(PY) -m stripline.experiments timing pulse_pairs rate_rhic rate_eic1 rate_eic4 rate_eic16 buffers
	$(MAKE) figures readme

syn:
	$(PY) syn/run.py $(SYN_ARGS)

figures:
	$(PY) -m stripline.figures

readme:
	$(PY) -m stripline.readme

clean:
	rm -rf build
