// 64-bin counter memory indexed by position within the beam's spin pattern. Adds one to bin `phase`
// whenever `inc` is high. The read-modify-write takes three clocks, so the same bin must not be
// addressed again within two clocks: guaranteed for the live histogram by phase_len >= 4.
`default_nettype none
module phase_hist #(parameter CW = 32) (
    input  wire          clk,
    input  wire          rst,        // starts a 64-clock sweep that zeroes the memory
    input  wire          inc,
    input  wire [5:0]    phase,
    input  wire [5:0]    raddr,      // host read address, honoured when no increment is in flight
    output wire [CW-1:0] rdata
);
    reg [CW-1:0] mem [0:63];
    reg [CW-1:0] rd, sum;
    reg [5:0]    a1, a2;
    reg          v1, v2;
    reg [6:0]    sweep;
    wire         sweeping = !sweep[6];

    always @(posedge clk) begin
        rd <= mem[inc ? phase : raddr];
        if (sweeping)  mem[sweep[5:0]] <= 0;
        else if (v2)   mem[a2]         <= sum;

        a1 <= phase;  v1 <= inc && !sweeping && !rst;
        sum <= rd + 1'b1;
        a2 <= a1;     v2 <= v1 && !rst;

        if (rst)           sweep <= 0;
        else if (sweeping) sweep <= sweep + 1'b1;
    end
    assign rdata = rd;
endmodule
`default_nettype wire
