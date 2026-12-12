// Merge the channels' hits into one stream ordered by trigger time (ties: lower channel first).
//
// Picking the oldest of the visible heads is enough, although a channel with an empty FIFO may be in the
// middle of a hit: every channel takes the same fixed number of clocks from trigger to FIFO, so whatever
// is not visible yet was triggered later than everything that is. Change that (a window that ends early,
// say) and the merger has to wait for stragglers; the ordering check in stripline/check.py would show it.
//
// All pairs of heads are compared at once: N(N-1)/2 comparators, 28 for eight channels, in exchange for
// one hit every four clocks whatever N is. Timestamps are compared modulo 2^TS_W, valid while hits wait
// less than 2^(TS_W-1) clocks.
`default_nettype none
module time_merge #(
    parameter LOGN  = 3,
    parameter TS_W  = 32,
    parameter REC_W = 69
) (
    input  wire                        clk,
    input  wire                        rst,
    input  wire [(REC_W<<LOGN)-1:0]    recs,        // timestamp in the top TS_W bits of each record
    input  wire [(1<<LOGN)-1:0]        valid,
    output reg  [(1<<LOGN)-1:0]        pop,
    output reg                         out_valid,
    input  wire                        out_ready,
    output reg  [LOGN+REC_W-1:0]       out_data
);
    localparam N = 1 << LOGN;
    localparam [1:0] S_COMPARE = 0, S_DECIDE = 1, S_TAKE = 2, S_SEND = 3;
    reg [1:0]             st;
    reg [N-1:0]           v;
    reg [N*N-1:0]         before;       // before[i*N + j]: head i goes out before head j, for i != j
    reg [N-1:0]           win;
    reg [LOGN+REC_W-1:0]  won, choice;

    wire [REC_W-1:0]      rec [0:N-1];
    wire [N-1:0]          best;
    genvar g, h;
    generate for (g = 0; g < N; g = g + 1) begin : g_row
        assign rec[g] = recs[g*REC_W +: REC_W];
        wire [N-1:0] beats;
        for (h = 0; h < N; h = h + 1) begin : g_col
            if (g < h) begin : g_cmp
                wire [TS_W-1:0] d = rec[h][REC_W-1 -: TS_W] - rec[g][REC_W-1 -: TS_W];
                always @(posedge clk) begin
                    before[g*N + h] <= !d[TS_W-1];      // not younger: the lower channel wins a tie
                    before[h*N + g] <=  d[TS_W-1];
                end
            end
            if (g == h) begin : g_self
                always @(posedge clk) before[g*N + g] <= 1'b1;
            end
            assign beats[h] = before[g*N + h] || !v[h];
        end
        assign best[g] = v[g] && (&beats);
    end endgenerate

    integer i;
    always @* begin
        choice = 0;
        for (i = 0; i < N; i = i + 1)
            if (win[i]) choice = choice | {i[LOGN-1:0], recs[i*REC_W +: REC_W]};
    end

    always @(posedge clk) begin
        pop <= 0;
        if (rst) begin
            st <= S_COMPARE; out_valid <= 0; out_data <= 0; v <= 0; win <= 0;
        end else begin
            if (out_valid && out_ready) out_valid <= 0;
            case (st)
                S_COMPARE: begin
                    v <= valid;                     // heads that show up from here on wait for the next round
                    if (|valid) st <= S_DECIDE;
                end
                S_DECIDE: begin
                    win <= best;
                    pop <= best;                    // seen by the FIFO during S_TAKE, after which it may move on
                    st  <= S_TAKE;
                end
                S_TAKE: begin
                    won <= choice;
                    st  <= S_SEND;
                end
                default: if (!out_valid || out_ready) begin
                    out_data  <= won;
                    out_valid <= 1;
                    st        <= S_COMPARE;
                end
            endcase
        end
    end
endmodule
`default_nettype wire
