// Wrapper for place and route only. The bare top has more ports than the package has pins, so inputs are
// shifted in and outputs are folded down, with registers on both sides so that every reported path is a
// path inside the readout. The configuration is loaded at run time so it cannot be optimised away.
`default_nettype none
module pnr_top #(parameter LOGN = 3, FIFO_AW = 4, TMODE = 1) (
    input  wire clk, input wire rst_pin, input wire [7:0] din, input wire sel, input wire rdy_pin,
    output reg  [7:0] dout, output reg vld
);
    localparam NA = 12 << LOGN;
    localparam NC = 6 + 6*12 + LOGN + 3 + 6 + 1;
    reg rst; reg [7:0] d; reg s, rdy;
    reg [NA+7:0] as; reg [NA-1:0] adc;
    reg [NC+7:0] cs;
    always @(posedge clk) begin
        rst <= rst_pin; d <= din; s <= sel; rdy <= rdy_pin;
        as <= {as[NA-1:0], d};
        adc <= as[NA-1:0];
        if (s) cs <= {cs[NC-1:0], d};
    end
    wire ov; wire [LOGN+68:0] od; wire [31:0] mon; wire b, r;
    stripline #(.LOGN(LOGN), .FIFO_AW(FIFO_AW), .TMODE(TMODE)) u (
        .clk(clk), .rst(rst), .adc(adc), .run(cs[0]), .phase_last(cs[6:1]),
        .gate_thr(cs[7+:12]), .thr(cs[19+:12]), .thr_lo(cs[31+:12]), .amp_min(cs[43+:12]),
        .cfd_arm(cs[55+:12]), .pu_delta(cs[67+:12]), .mon_addr(cs[79+:6]), .mon_sel(cs[85+:3]),
        .mon_ch(cs[88+:LOGN]), .mon_data(mon), .any_busy(b), .any_relock(r),
        .out_valid(ov), .out_ready(rdy), .out_data(od));
    reg [LOGN+68:0] oh; reg [31:0] mh; reg bh, rh; reg [3:0] k;
    always @(posedge clk) begin
        k <= rst ? 4'd0 : k + 1'b1;
        if (ov && rdy) oh <= od; else oh <= oh >> 8;
        if (k == 0) mh <= mon; else mh <= mh >> 8;
        bh <= b; rh <= r;
        dout <= oh[7:0] ^ mh[7:0] ^ {6'b0, bh, rh};
        vld  <= ov;
    end
endmodule
`default_nettype wire
