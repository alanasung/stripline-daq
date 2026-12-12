PY      ?= .venv/bin/python
BIN     := $(dir $(PY))
# The tools cache ~180 MB of compiled WebAssembly. Keep it in the project, not the home directory; `make slim` drops it.
export YOWASP_CACHE_DIR := $(CURDIR)/build/yowasp
YOSYS   ?= $(BIN)yowasp-yosys
FIFO_AW ?= 4
RTL     := $(wildcard rtl/*.v)
CXXINC  := $(shell $(PY) -c "import yowasp_yosys,os;print(os.path.join(os.path.dirname(yowasp_yosys.__file__),'share/include/backends/cxxrtl/runtime'))")

build/tb_%.vvp: $(RTL) tb/tb_stripline.v
	@mkdir -p build
	iverilog -g2005 -Wall -Ptb_stripline.FIFO_AW=$* -o $@ $^

build/sim_%: $(RTL) sim/cxxrtl_main.cc
	@mkdir -p build/cxx_$*
	$(YOSYS) -q -p "read_verilog $(RTL); chparam -set FIFO_AW $* stripline; hierarchy -top stripline; rename -top stripline; proc; flatten; write_cxxrtl build/cxx_$*/stripline_cxxrtl.h"
	$(CXX) -std=c++17 -O3 -DNDEBUG -w -I$(CXXINC) -Ibuild/cxx_$* -o $@ sim/cxxrtl_main.cc
