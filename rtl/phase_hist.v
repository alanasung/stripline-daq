// 64-bin counter memory indexed by position within the beam's spin pattern. Adds one to bin `phase`
// whenever `inc` is high. The read-modify-write spans four clocks, so the same bin must not come round
// again sooner: guaranteed for the live histogram by phase_len >= 4.
//
// LUT RAM rather than block RAM: an ECP5 block RAM without its output register takes 4.3 ns to answer,
// which leaves nothing of a 5 ns clock, and Yosys does not infer that register.
`default_nettype none
module phase_hist #(parameter CW = 32) (
    input  wire          clk,
    input  wire          rst,        // starts a 64-clock sweep that zeroes the memory
    input  wire          inc,
    input  wire [5:0]    phase,
    input  wire [5:0]    raddr,      // host read address, honoured when no increment is in flight
    output wire [CW-1:0] rdata
);
    (* ram_style = "distributed" *)
    reg [CW-1:0] mem [0:63];
    reg [CW-1:0] rd, rd2, sum;
    reg [5:0]    a0, a1, a2, a3;
    reg          v0, v1, v2, v3;
    reg [6:0]    sweep;
    wire         sweeping = !sweep[6];

    always @(posedge clk) begin
        a0  <= inc ? phase : raddr;
        rd  <= mem[a0];
        rd2 <= rd;
        if (sweeping)  mem[sweep[5:0]] <= 0;
        else if (v3)   mem[a3]         <= sum;

        sum <= rd2 + 1'b1;
        v0 <= inc && !sweeping && !rst;
        v1 <= v0 && !rst;  a1 <= a0;
        v2 <= v1 && !rst;  a2 <= a1;
        v3 <= v2 && !rst;  a3 <= a2;

        if (rst)           sweep <= 0;
        else if (sweeping) sweep <= sweep + 1'b1;
    end
    assign rdata = rd2;
endmodule
`default_nettype wire
