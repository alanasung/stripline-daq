// FIFO of 2^AW entries with a registered head: `dout` is a flip-flop output, not a memory output, and
// counts as one entry more. A push that finds the memory full is refused and reported on `refused` in
// the same cycle: the caller has to account for it, the data is gone.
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
    output reg  [W-1:0] dout,
    output reg          valid
);
    (* ram_style = "distributed" *)
    reg [W-1:0]  mem [0:(1<<AW)-1];
    reg [AW-1:0] wp, rp;
    reg [AW:0]   level;
    reg          some;                    // level != 0
    wire full    = level[AW];
    assign refused = push && full;
    wire do_push = push && !full;
    wire refill  = (!valid || pop) && some;

    always @(posedge clk) begin
        if (do_push) mem[wp] <= din;
        if (!valid || pop) dout <= mem[rp];
        if (rst) begin
            wp <= 0; rp <= 0; level <= 0; some <= 0; valid <= 0;
        end else begin
            if (do_push) wp <= wp + 1'b1;
            if (refill)  rp <= rp + 1'b1;
            if (do_push && !refill)      level <= level + 1'b1;
            else if (!do_push && refill) level <= level - 1'b1;
            some  <= do_push || (some && !(refill && level == 1));
            valid <= refill || (valid && !pop);
        end
    end
endmodule
`default_nettype wire
