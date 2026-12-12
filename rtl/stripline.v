// 2^LOGN strips into one time-ordered hit stream with valid/ready back-pressure.
// The sample clock is the only clock: one ADC sample per strip per cycle.
`default_nettype none
module stripline #(
    parameter LOGN    = 3,
    parameter ADC_W   = 12,
    parameter TS_W    = 32,
    parameter WIN     = 10,
    parameter FIFO_AW = 4,
    parameter TMODE   = 2,
    parameter LMAX    = WIN + 12,
    parameter REC_W   = TS_W + ADC_W + 25
) (
    input  wire                        clk,
    input  wire                        rst,
    input  wire [(ADC_W<<LOGN)-1:0]    adc,
    input  wire                        run,         // gates new triggers and the live-time counters
    input  wire [5:0]                  phase_last,  // samples in one spin-pattern period, minus one (>= 3)
    input  wire [ADC_W-1:0]            gate_thr, thr, thr_lo, amp_min, cfd_arm, pu_delta,
    output wire                        out_valid,
    input  wire                        out_ready,
    output wire [LOGN+REC_W-1:0]       out_data,    // {channel, t, amp, le_off, cf_off, cf_ok, sat, pile-up}
    input  wire [LOGN-1:0]             mon_ch,
    input  wire [2:0]                  mon_sel,     // 0 trig 1 supp 2 drop 3 push 4 tail 5 live[] 6 drop[]
    input  wire [5:0]                  mon_addr,
    output reg  [31:0]                 mon_data,
    output wire                        any_busy,
    output wire                        any_relock
);
    localparam N   = 1 << LOGN;
    // Sample 0 is the first one clocked in after reset; it reaches the state machine LAT clocks later.
    localparam LAT = 3;

    reg  [TS_W-1:0] ts_m;
    reg  [5:0]      phase_m;
    reg  [LAT-1:0]  run_d;
    reg  [1:0]      lead;
    always @(posedge clk) begin
        if (rst) begin
            ts_m <= 0; phase_m <= 0; run_d <= 0; lead <= LAT;
        end else begin
            run_d <= {run_d[LAT-2:0], run};
            if (lead != 0) lead <= lead - 1'b1;
            else begin
                ts_m    <= ts_m + 1'b1;
                phase_m <= (phase_m == phase_last) ? 6'd0 : phase_m + 1'b1;
            end
        end
    end

    wire [(REC_W<<LOGN)-1:0] recs;
    wire [N-1:0]             empty, pop, busy, relock;
    wire [31:0]              c [0:N*8-1];

    genvar g;
    generate for (g = 0; g < N; g = g + 1) begin : g_ch
        strip_channel #(.ADC_W(ADC_W), .TS_W(TS_W), .WIN(WIN), .FIFO_AW(FIFO_AW), .TMODE(TMODE)) u_ch (
            .clk(clk), .rst(rst), .adc(adc[g*ADC_W +: ADC_W]),
            .run_m(run_d[LAT-1]), .ts_m(ts_m), .phase_m(phase_m),
            .gate_thr(gate_thr), .thr(thr), .thr_lo(thr_lo), .amp_min(amp_min),
            .cfd_arm(cfd_arm), .pu_delta(pu_delta),
            .pop(pop[g]), .rec(recs[g*REC_W +: REC_W]), .rec_empty(empty[g]),
            .mon_addr(mon_addr), .mon_live(c[g*8+5]), .mon_drop(c[g*8+6]),
            .n_trig(c[g*8+0]), .n_supp(c[g*8+1]), .n_drop(c[g*8+2]), .n_push(c[g*8+3]), .n_tail(c[g*8+4]),
            .busy(busy[g]), .relocking(relock[g]));
        assign c[g*8+7] = 32'd0;
    end endgenerate
    assign any_busy   = |busy;
    assign any_relock = |relock;

    always @(posedge clk) mon_data <= c[{mon_ch, mon_sel}];

    time_merge #(.LOGN(LOGN), .TS_W(TS_W), .REC_W(REC_W), .LMAX(LMAX)) u_merge (
        .clk(clk), .rst(rst), .now(ts_m), .recs(recs), .empty(empty), .pop(pop),
        .out_valid(out_valid), .out_ready(out_ready), .out_data(out_data));
endmodule
`default_nettype wire
