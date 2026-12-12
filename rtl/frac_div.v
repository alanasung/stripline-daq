// q = floor(32 * num / den) for 0 <= num <= den, den > 0, one quotient bit per clock (6 clocks).
`default_nettype none
module frac_div #(parameter W = 16) (
    input  wire         clk,
    input  wire         rst,
    input  wire         start,
    input  wire [W-1:0] num,
    input  wire [W-1:0] den,
    output reg  [5:0]   q,
    output reg          done
);
    reg [W:0]   rem;
    reg [W-1:0] d;
    reg [2:0]   left;
    wire [W:0]  diff = rem - {1'b0, d};
    wire        ge   = !diff[W];        // rem < 2*den always, so bit W is a clean borrow

    always @(posedge clk) begin
        done <= 1'b0;
        if (rst) begin
            left <= 0; rem <= 0; d <= 0; q <= 0;
        end else if (start) begin
            rem <= {1'b0, num}; d <= den; q <= 0; left <= 3'd6;
        end else if (left != 0) begin
            q    <= {q[4:0], ge};
            rem  <= ge ? {diff[W-1:0], 1'b0} : {rem[W-1:0], 1'b0};
            left <= left - 1'b1;
            done <= (left == 1);
        end
    end
endmodule
`default_nettype wire
