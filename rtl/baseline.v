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
    output reg  signed [ADC_W:0]   s,          // pedestal-subtracted sample
    output reg                     sat,        // raw sample was at full scale
    output wire                    relocking
);
    localparam BW = ADC_W + BF;

    reg  [ADC_W-1:0]      x;
    reg                   have_x, seeded;
    reg  [BW-1:0]         base;
    reg  signed [BW:0]    err;
    reg                   loud;
    reg  [3:0]            hold;
    reg  [RELOCK:0]       frozen;

    wire                  quiet_enough = (hold == 0) && !loud;
    assign                relocking    = frozen[RELOCK];
    wire                  learn        = quiet_enough || relocking;
    wire signed [BW:0]    step         = err >>> K;
    // err is one clock old, so a tracker sitting at zero can be told to step down once too often.
    // Clamp it there; otherwise a channel stuck at zero would wrap round to full scale.
    wire signed [BW:0]    next         = $signed({1'b0, base}) + step;
    wire signed [ADC_W:0] gate_s       = $signed({1'b0, gate_thr});

    always @(posedge clk) begin
        if (rst) begin
            x <= 0; have_x <= 0; seeded <= 0; base <= 0; err <= 0;
            s <= 0; sat <= 0; loud <= 0; hold <= 0; frozen <= 0;
        end else begin
            x      <= adc;
            have_x <= 1'b1;
            if (have_x && !seeded) begin
                // The first sample seeds the average instead of waiting several time constants.
                base   <= {x, {BF{1'b0}}};
                seeded <= 1'b1;
                s      <= 0;
                sat    <= 0;
                err    <= 0;
            end else if (seeded) begin
                s    <= $signed({1'b0, x}) - $signed({1'b0, base[BW-1:BF]});
                sat  <= &x;
                err  <= $signed({1'b0, x, {BF{1'b0}}}) - $signed({1'b0, base});
                loud <= (s >= gate_s) || (s <= -gate_s);
                if (loud)           hold <= HOLD;
                else if (hold != 0) hold <= hold - 1'b1;
                if (quiet_enough)    frozen <= 0;
                else if (!relocking) frozen <= frozen + 1'b1;
                if (learn) base <= next[BW] ? {BW{1'b0}} : next[BW-1:0];
            end
        end
    end
endmodule
`default_nettype wire
