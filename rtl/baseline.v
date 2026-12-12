// Pedestal tracker and subtractor.
//
// base is a fixed-point running average (BF fractional bits, time constant 2^K samples) that only
// learns from quiet samples. A sample is quiet when |s| < gate_thr, and after any loud sample the
// average stays frozen for HOLD more samples, so pulses and their tails do not drag it upwards.
//
// BF must not be smaller than K: the step is err / 2^K rounded down, so errors below 2^(K-BF) counts are
// never corrected from below. With BF = 8 and K = 10 the pedestal settled four counts low.
//
// Freezing has a failure mode: if the pedestal steps by more than gate_thr, every sample is loud and the
// tracker would stay frozen for ever. After 2^RELOCK consecutive frozen samples it is forced to learn
// until a quiet stretch returns. `relocking` is exported so that this can be counted.
`default_nettype none
module baseline #(
    parameter ADC_W  = 12,
    parameter BF     = 12,
    parameter K      = 10,
    parameter HOLD   = 8,
    parameter RELOCK = 12
) (
    input  wire                    clk,
    input  wire                    rst,
    input  wire [ADC_W-1:0]        adc,
    input  wire [ADC_W-1:0]        gate_thr,
    (* keep *)
    output reg  signed [ADC_W:0]   s,          // pedestal-subtracted sample
    output reg                     sat,        // raw sample was at full scale
    output wire                    relocking
);
    localparam BW = ADC_W + BF;

    reg  [ADC_W-1:0]      x;
    reg                   have_x, seeded;
    reg  [BW-1:0]         base;
    reg  signed [BW:0]    err;
    (* keep *)
    reg  signed [ADC_W:0] s_gate;                 // copy of s that only drives the two comparisons below
    reg                   over, under, loud, low_base;
    reg  [3:0]            hold;
    reg  [RELOCK:0]       frozen;

    wire                  quiet_enough = (hold == 0) && !loud;
    assign                relocking    = frozen[RELOCK];
    reg                   learn;
    wire signed [BW:0]    step         = err >>> K;
    // err is one clock old, so a tracker near zero can be told to step down once too often. Ignore downward
    // steps below one count (judged on the previous average, which is close enough); otherwise a channel stuck at zero would wrap round to full scale.
    wire                  at_floor     = low_base && err[BW];
    reg  signed [ADC_W:0] gate_hi, gate_lo;       // +gate_thr and -gate_thr

    always @(posedge clk) begin
        gate_hi <= $signed({1'b0, gate_thr});
        gate_lo <= -$signed({1'b0, gate_thr});
        if (rst) begin
            x <= 0; have_x <= 0; seeded <= 0; base <= 0; err <= 0;
            s <= 0; s_gate <= 0; sat <= 0; over <= 0; under <= 0; loud <= 0; learn <= 0; low_base <= 0; hold <= 0; frozen <= 0;
        end else begin
            x      <= adc;
            have_x <= 1'b1;
            if (have_x && !seeded) begin
                // The first sample seeds the average instead of waiting several time constants.
                base   <= {x, {BF{1'b0}}};
                seeded <= 1'b1;
                s      <= 0;
                s_gate <= 0;
                sat    <= 0;
                err    <= 0;
            end else if (seeded) begin
                s    <= $signed({1'b0, x}) - $signed({1'b0, base[BW-1:BF]});
                s_gate <= $signed({1'b0, x}) - $signed({1'b0, base[BW-1:BF]});
                sat  <= &x;
                err  <= $signed({1'b0, x, {BF{1'b0}}}) - $signed({1'b0, base});
                over  <= s_gate >= gate_hi;
                under <= s_gate <= gate_lo;
                loud  <= over || under;
                low_base <= base[BW-1:BF] == 0;
                if (loud)           hold <= HOLD;
                else if (hold != 0) hold <= hold - 1'b1;
                if (quiet_enough)    frozen <= 0;
                else if (!relocking) frozen <= frozen + 1'b1;
                learn <= quiet_enough || relocking;
                if (learn && !at_floor) base <= base + step[BW-1:0];
            end
        end
    end
endmodule
`default_nettype wire
