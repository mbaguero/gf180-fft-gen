// Pipelined signed multiplier.
//
// Clock 1 registers the operands. Clock 2 multiplies i_a by the low and high
// halves of i_b separately. Clock 3 adds the two partial products. Splitting
// the multiplication keeps each stage well inside a 25 ns clock at the slow
// corner. Latency is three clocks, and new operands are accepted every clock.
//
// Both sides use ready/valid handshakes: a transfer happens on a clock edge
// where valid and ready are both high. The whole pipeline waits while a product
// is on the output and the receiver isn't ready.
//
// Operands and product are two's complement, but the ports and registers are
// not declared signed: Yosys copies that keyword into the netlist, and the
// timing tool OpenSTA cannot read it.
`default_nettype none

module gf180fft_mul #(
    parameter A_WIDTH = 16,
    parameter B_WIDTH = 16
) (
    input  wire                       clk,
    input  wire                       rst,
    input  wire                       i_valid,
    output wire                       i_ready,
    input  wire [A_WIDTH-1:0]         i_a,
    input  wire [B_WIDTH-1:0]         i_b,
    output reg                        o_valid,
    input  wire                       o_ready,
    output reg  [A_WIDTH+B_WIDTH-1:0] o_p
);

    localparam LOW  = B_WIDTH / 2;
    localparam HIGH = B_WIDTH - LOW;

    reg [1:0]              valid_q;
    reg [A_WIDTH-1:0]      a_q;
    reg [B_WIDTH-1:0]      b_q;
    reg [A_WIDTH+LOW-1:0]  low_q;
    reg [A_WIDTH+HIGH-1:0] high_q;

    wire step = ~o_valid | o_ready;
    assign i_ready = step;

    // Only the valid flags are reset.
    always @(posedge clk) begin
        if (rst) begin
            valid_q <= 2'b00;
            o_valid <= 1'b0;
        end else if (step) begin
            valid_q <= {valid_q[0], i_valid};
            o_valid <= valid_q[1];
        end
    end

    // The low half of b carries no sign, so it gets a leading zero.
    always @(posedge clk) if (step) begin
        a_q    <= i_a;
        b_q    <= i_b;
        low_q  <= $signed(a_q) * $signed({1'b0, b_q[LOW-1:0]});
        high_q <= $signed(a_q) * $signed(b_q[B_WIDTH-1:LOW]);
        o_p    <= {high_q, {LOW{1'b0}}} + {{HIGH{low_q[A_WIDTH+LOW-1]}}, low_q};
    end

endmodule

`default_nettype wire
