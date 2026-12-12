// First-word-fall-through FIFO. A push into a full FIFO is refused and reported on `refused` in the same
// cycle: the caller has to account for it, the data is gone.
`default_nettype none
module hit_fifo #(
    parameter W  = 72,
    parameter AW = 4
) (
    input  wire         clk,
    input  wire         rst,
    input  wire         push,
    input  wire [W-1:0] din,
    output wire         refused,
    input  wire         pop,
    output wire [W-1:0] dout,
    output wire         empty,
    output reg  [AW:0]  level
);
    reg [W-1:0]  mem [0:(1<<AW)-1];
    reg [AW-1:0] wp, rp;
    wire full    = level[AW];
    assign empty   = (level == 0);
    assign refused = push && full;
    assign dout    = mem[rp];
    wire do_push = push && !full;
    wire do_pop  = pop && !empty;

    always @(posedge clk) begin
        if (do_push) mem[wp] <= din;
        if (rst) begin
            wp <= 0; rp <= 0; level <= 0;
        end else begin
            if (do_push) wp <= wp + 1'b1;
            if (do_pop)  rp <= rp + 1'b1;
            level <= level + {{AW{1'b0}}, do_push} - {{AW{1'b0}}, do_pop};
        end
    end
endmodule
`default_nettype wire
