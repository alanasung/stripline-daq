// Same protocol as tb/tb_stripline.v, driving the RTL that Yosys compiled to C++. Reads frames from
// stdin so long physics runs need no stimulus file on disk.
#include "stripline_cxxrtl.h"
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#ifndef LOGN
#define LOGN 3
#endif
static constexpr int N = 1 << LOGN;

// CXXRTL makes an output a `wire` when it is a register and a plain `value` when it is not.
template <size_t B> static const cxxrtl::value<B> &now(const cxxrtl::value<B> &v) { return v; }
template <size_t B> static const cxxrtl::value<B> &now(const cxxrtl::wire<B> &w) { return w.curr; }

int main(int argc, char **argv) {
    if (argc != 8) {
        fprintf(stderr, "usage: %s phase_last gate_thr thr thr_lo amp_min cfd_arm pu_delta < frames\n", argv[0]);
        return 2;
    }
    cxxrtl_design::p_stripline top;
    auto arg = [&](int i) { return (uint32_t)strtoul(argv[i], nullptr, 10); };
    top.p_phase__last.set<uint32_t>(arg(1));
    top.p_gate__thr.set<uint32_t>(arg(2));
    top.p_thr.set<uint32_t>(arg(3));
    top.p_thr__lo.set<uint32_t>(arg(4));
    top.p_amp__min.set<uint32_t>(arg(5));
    top.p_cfd__arm.set<uint32_t>(arg(6));
    top.p_pu__delta.set<uint32_t>(arg(7));

    auto tick = [&] {
        top.p_clk.set(true);  top.step();
        top.p_clk.set(false); top.step();
    };
    top.p_rst.set(true); top.step(); tick(); tick(); top.p_rst.set(false);

    std::vector<uint16_t> buf((N + 1) * 4096);
    uint64_t cyc = 0, relocks = 0, unstable = 0;
    bool was_stalled = false;
    cxxrtl::value<LOGN + 69> held = now(top.p_out__data);
    size_t got;
    while ((got = fread(buf.data(), 2 * (N + 1), 4096, stdin)) > 0) {
        for (size_t f = 0; f < got; f++) {
            const uint16_t *w = &buf[f * (N + 1)];
            for (int b = 0; b < (int)(sizeof(top.p_adc.data) / 4); b++) top.p_adc.data[b] = 0;
            for (int i = 0; i < N; i++) {
                int bit = 12 * i;
                uint64_t v = (uint64_t)(w[i] & 0xfff) << (bit & 31);
                top.p_adc.data[bit >> 5] |= (uint32_t)v;
                if (v >> 32) top.p_adc.data[(bit >> 5) + 1] |= (uint32_t)(v >> 32);
            }
            bool rdy = w[N] & 1;
            top.p_out__ready.set(rdy);
            top.p_run.set((bool)(w[N] & 2));
            bool ov = now(top.p_out__valid).data[0];
            if (was_stalled && !(ov && now(top.p_out__data) == held)) unstable++;
            if (ov && rdy) {
                const auto &d = now(top.p_out__data);
                printf("H %" PRIu64 " %02x%08x%08x\n", cyc, d.data[2], d.data[1], d.data[0]);
            }
            was_stalled = ov && !rdy;
            held = now(top.p_out__data);
            if (now(top.p_any__relock).data[0]) relocks++;
            tick();
            cyc++;
        }
    }
    top.p_run.set(false);
    top.p_out__ready.set(false);
    auto mon = [&](int ch, int sel, int addr) {
        top.p_mon__ch.set<uint32_t>(ch); top.p_mon__sel.set<uint32_t>(sel); top.p_mon__addr.set<uint32_t>(addr);
        for (int i = 0; i < 6; i++) tick();
        return now(top.p_mon__data).data[0];
    };
    for (int i = 0; i < N; i++) for (int j = 0; j < 5; j++) printf("C %d %d %u\n", i, j, mon(i, j, 0));
    for (int i = 0; i < N; i++) for (int j = 5; j < 7; j++) for (int k = 0; k < 64; k++)
        printf("P %d %d %d %u\n", i, j, k, mon(i, j, k));
    printf("E %" PRIu64 " %" PRIu64 " %" PRIu64 " %d\n", cyc, relocks, unstable, (int)now(top.p_out__valid).data[0]);
    return 0;
}
