// File-driven bench for Icarus. Input: little-endian 16-bit words, 2^LOGN ADC samples then one control
// word (bit 0 out_ready, bit 1 run) per clock. Everything random lives in the stimulus file, so a run is
// reproduced by its file alone. sim/cxxrtl_main.cc reads the same file and prints the same text.

`default_nettype none
module tb_stripline;
    parameter LOGN = 3, FIFO_AW = 4, TMODE = 2;
    localparam N = 1 << LOGN;

    reg clk = 0, rst = 1;
    reg [12*N-1:0] adc = 0;
    reg run = 0, rdy = 0;
    reg [5:0] phase_last;
    reg [11:0] gate_thr, thr, thr_lo, amp_min, cfd_arm, pu_delta;
    reg [LOGN-1:0] mon_ch = 0; reg [2:0] mon_sel = 0; reg [5:0] mon_addr = 0;
    wire [31:0] mon_data; wire ov, any_busy, any_relock; wire [LOGN+68:0] od;

    stripline #(.LOGN(LOGN), .FIFO_AW(FIFO_AW), .TMODE(TMODE)) dut (
        .clk(clk), .rst(rst), .adc(adc), .run(run), .phase_last(phase_last),
        .gate_thr(gate_thr), .thr(thr), .thr_lo(thr_lo), .amp_min(amp_min), .cfd_arm(cfd_arm),
        .pu_delta(pu_delta), .out_valid(ov), .out_ready(rdy), .out_data(od),
        .mon_ch(mon_ch), .mon_sel(mon_sel), .mon_addr(mon_addr), .mon_data(mon_data),
        .any_busy(any_busy), .any_relock(any_relock));

    reg [8*256-1:0] fn_in, fn_out;
    reg [16*(N+1)-1:0] frame;
    reg [LOGN+68:0] held; reg was_stalled = 0;
    integer fi, fo, n, i, j, k, cyc, relocks, unstable;

    task tick; begin #1 clk = 1; #1 clk = 0; end endtask
    task need(input integer ok, input [8*16-1:0] what);
        if (!ok) begin $display("missing +%0s", what); $finish; end
    endtask

    initial begin
        need($value$plusargs("in=%s", fn_in), "in");
        need($value$plusargs("out=%s", fn_out), "out");
        need($value$plusargs("phase_last=%d", phase_last), "phase_last");
        need($value$plusargs("gate_thr=%d", gate_thr), "gate_thr");
        need($value$plusargs("thr=%d", thr), "thr");
        need($value$plusargs("thr_lo=%d", thr_lo), "thr_lo");
        need($value$plusargs("amp_min=%d", amp_min), "amp_min");
        need($value$plusargs("cfd_arm=%d", cfd_arm), "cfd_arm");
        need($value$plusargs("pu_delta=%d", pu_delta), "pu_delta");
        fi = $fopen(fn_in, "rb"); fo = $fopen(fn_out, "w");
        if (fi == 0 || fo == 0) begin $display("cannot open files"); $finish; end
        tick; tick; rst = 0;
        cyc = 0; relocks = 0; unstable = 0;
        n = $fread(frame, fi);
        while (n == 2*(N+1)) begin
            for (i = 0; i < N; i = i + 1)
                // $fread fills big-endian: word i sits i*16 bits below the top, bytes swapped.
                adc[i*12 +: 12] = {frame[16*(N-i) +: 4], frame[16*(N-i)+8 +: 8]};
            {run, rdy} = frame[9:8];
            #0;
            if (was_stalled && !(ov && od === held)) unstable = unstable + 1;
            if (ov && rdy) $fwrite(fo, "H %0d %h\n", cyc, od);
            was_stalled = ov && !rdy; held = od;
            if (any_relock) relocks = relocks + 1;
            tick;
            cyc = cyc + 1;
            n = $fread(frame, fi);
        end
        run = 0; rdy = 0;
        for (i = 0; i < N; i = i + 1) for (j = 0; j < 5; j = j + 1) begin
            mon_ch = i; mon_sel = j; repeat (6) tick;
            $fwrite(fo, "C %0d %0d %0d\n", i, j, mon_data);
        end
        for (i = 0; i < N; i = i + 1) for (j = 5; j < 7; j = j + 1) for (k = 0; k < 64; k = k + 1) begin
            mon_ch = i; mon_sel = j; mon_addr = k; repeat (6) tick;
            $fwrite(fo, "P %0d %0d %0d %0d\n", i, j, k, mon_data);
        end
        $fwrite(fo, "E %0d %0d %0d %0d\n", cyc, relocks, unstable, ov);
        $fclose(fo); $finish;
    end
endmodule
`default_nettype wire
