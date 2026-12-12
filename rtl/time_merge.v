// Merge the channels' hits into one stream ordered by trigger time (ties: lower channel first).
//
// A channel with an empty FIFO may still be measuring an earlier hit, so the oldest visible hit is not
// necessarily the oldest hit. Every hit reaches its FIFO within LMAX clocks of its trigger; a head is
// only eligible once it is at least that old, which makes the choice final without any handshake.
//
// The selection is a registered tournament, one hit every 5 + log2(N) clocks, to keep the 32-bit
// comparisons short. Timestamps are compared modulo 2^32, valid while hits wait less than 2^31 clocks.
`default_nettype none
module time_merge #(
    parameter LOGN  = 3,
    parameter TS_W  = 32,
    parameter REC_W = 69,
    parameter LMAX  = 24
) (
    input  wire                        clk,
    input  wire                        rst,
    input  wire [TS_W-1:0]             now,
    input  wire [(REC_W<<LOGN)-1:0]    recs,        // timestamp in the top TS_W bits of each record
    input  wire [(1<<LOGN)-1:0]        empty,
    output reg  [(1<<LOGN)-1:0]        pop,
    output reg                         out_valid,
    input  wire                        out_ready,
    output reg  [LOGN+REC_W-1:0]       out_data
);
    localparam N = 1 << LOGN;
    localparam [2:0] S_SNAP = 0, S_AGE = 1, S_ELIG = 2, S_TREE = 3, S_SEND = 4;
    reg [2:0]       st;
    reg [1:0]       lvl;
    reg [TS_W-1:0]  now_r;
    reg [TS_W-1:0]  t   [0:N-1];
    reg [TS_W-1:0]  age [0:N-1];
    reg             v   [0:N-1];
    reg [LOGN-1:0]  id  [0:N-1];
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
            st <= S_SNAP; lvl <= 0; out_valid <= 0; out_data <= 0; now_r <= 0;
            for (i = 0; i < N; i = i + 1) begin t[i] <= 0; age[i] <= 0; v[i] <= 0; id[i] <= 0; end
        end else begin
            if (out_valid && out_ready) out_valid <= 0;
            case (st)
                S_SNAP: begin
                    now_r <= now;
                    for (i = 0; i < N; i = i + 1) begin
                        t[i]  <= rec_a[i][REC_W-1 -: TS_W];
                        v[i]  <= !empty[i];
                        id[i] <= i;
                    end
                    if (pop == 0) st <= S_AGE;          // let the FIFO just popped advance first
                end
                S_AGE: begin
                    for (i = 0; i < N; i = i + 1) age[i] <= now_r - t[i];
                    st <= S_ELIG;
                end
                S_ELIG: begin
                    for (i = 0; i < N; i = i + 1) v[i] <= v[i] && (age[i] >= LMAX);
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
                    if (lvl == LOGN - 1) st <= S_SEND;
                end
                default: begin
                    if (!v[0]) st <= S_SNAP;
                    else if (!out_valid || out_ready) begin
                        out_data   <= {id[0], rec_a[id[0]]};
                        out_valid  <= 1;
                        pop[id[0]] <= 1;
                        st         <= S_SNAP;
                    end
                end
            endcase
        end
    end
endmodule
`default_nettype wire
