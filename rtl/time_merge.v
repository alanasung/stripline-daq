// Merge the channels' hits into one stream ordered by trigger time (ties: lower channel first).
//
// Picking the oldest of the visible heads is enough, although a channel with an empty FIFO may be in the
// middle of a hit: every channel takes the same fixed number of clocks from trigger to FIFO, so whatever
// is not visible yet was triggered later than everything that is. Change that (a window that ends early,
// say) and the merger has to wait for stragglers; the ordering check in stripline/check.py would show it.
//
// The selection is a registered tournament, one hit every 3 + log2(N) clocks, to keep the 32-bit
// comparisons short. Timestamps are compared modulo 2^32, valid while hits wait less than 2^31 clocks.
`default_nettype none
module time_merge #(
    parameter LOGN  = 3,
    parameter TS_W  = 32,
    parameter REC_W = 69
) (
    input  wire                        clk,
    input  wire                        rst,
    input  wire [(REC_W<<LOGN)-1:0]    recs,        // timestamp in the top TS_W bits of each record
    input  wire [(1<<LOGN)-1:0]        empty,
    output reg  [(1<<LOGN)-1:0]        pop,
    output reg                         out_valid,
    input  wire                        out_ready,
    output reg  [LOGN+REC_W-1:0]       out_data
);
    localparam N = 1 << LOGN;
    localparam [2:0] S_SNAP = 0, S_TREE = 1, S_PICK = 2, S_SEND = 3;
    reg [2:0]       st;
    reg [1:0]       lvl;
    reg [TS_W-1:0]  t   [0:N-1];
    reg             v   [0:N-1];
    reg [LOGN-1:0]  id  [0:N-1];
    reg [LOGN+REC_W-1:0] won;
    integer i;

    wire [REC_W-1:0] rec_a [0:N-1];
    genvar g;
    generate for (g = 0; g < N; g = g + 1) begin : g_rec
        assign rec_a[g] = recs[g*REC_W +: REC_W];
    end endgenerate

    // Pairwise comparators; only the first N >> (level+1) are meaningful at each level.
    wire [N/2-1:0] pick_hi;
    generate for (g = 0; g < N/2; g = g + 1) begin : g_cmp
        wire [TS_W-1:0] d = t[2*g+1] - t[2*g];              // negative: the upper one is older
        assign pick_hi[g] = v[2*g+1] && (!v[2*g] || d[TS_W-1]);
    end endgenerate

    always @(posedge clk) begin
        pop <= 0;
        if (rst) begin
            st <= S_SNAP; lvl <= 0; out_valid <= 0; out_data <= 0;
            for (i = 0; i < N; i = i + 1) begin t[i] <= 0; v[i] <= 0; id[i] <= 0; end
        end else begin
            if (out_valid && out_ready) out_valid <= 0;
            case (st)
                S_SNAP: begin
                    for (i = 0; i < N; i = i + 1) begin
                        t[i]  <= rec_a[i][REC_W-1 -: TS_W];
                        v[i]  <= !empty[i];
                        id[i] <= i;
                    end
                    lvl <= 0;
                    st  <= S_TREE;
                end
                S_TREE: begin
                    for (i = 0; i < N/2; i = i + 1) begin
                        t[i]  <= pick_hi[i] ? t[2*i+1]  : t[2*i];
                        id[i] <= pick_hi[i] ? id[2*i+1] : id[2*i];
                        v[i]  <= v[2*i+1] || v[2*i];
                    end
                    lvl <= lvl + 1'b1;
                    if (lvl == LOGN - 1) st <= S_PICK;
                end
                S_PICK: begin
                    won <= {id[0], rec_a[id[0]]};
                    if (v[0]) pop[id[0]] <= 1;          // the FIFO advances during S_SEND
                    st  <= v[0] ? S_SEND : S_SNAP;
                end
                default: if (!out_valid || out_ready) begin
                    out_data  <= won;
                    out_valid <= 1;
                    st        <= S_SNAP;
                end
            endcase
        end
    end
endmodule
`default_nettype wire
