// Pipelined signed multiplier.
//
// Clock 1 registers the operands. Clock 2 multiplies i_a by each quarter of
// i_b. Clocks 3 and 4 add the four partial products in pairs. Splitting the
// multiplication keeps each stage well inside a 25 ns clock at the slow
// corner. Latency is four clocks, and new operands are accepted every clock.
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

    // Each half of i_b is split again, into quarters 0 to 3.
    localparam Q0 = LOW / 2;
    localparam Q1 = LOW - Q0;
    localparam Q2 = HIGH / 2;
    localparam Q3 = HIGH - Q2;

    reg [2:0]              valid_q;
    reg [A_WIDTH-1:0]      a_q;
    reg [B_WIDTH-1:0]      b_q;
    reg [A_WIDTH+Q0-1:0]   part0_q;
    reg [A_WIDTH+Q1-1:0]   part1_q;
    reg [A_WIDTH+Q2-1:0]   part2_q;
    reg [A_WIDTH+Q3-1:0]   part3_q;
    reg [A_WIDTH+LOW-1:0]  low_q;
    reg [A_WIDTH+HIGH-1:0] high_q;

    wire step = ~o_valid | o_ready;
    assign i_ready = step;

    // Only the valid flags are reset.
    always @(posedge clk) begin
        if (rst) begin
            valid_q <= 3'b000;
            o_valid <= 1'b0;
        end else if (step) begin
            valid_q <= {valid_q[1:0], i_valid};
            o_valid <= valid_q[2];
        end
    end

    // Each register loads only when a valid sample arrives, so that its clock can
    // stop otherwise. Only the top quarter of b carries a sign. The others get a
    // leading zero.
    always @(posedge clk) begin
        if (step & i_valid) begin
            a_q <= i_a;
            b_q <= i_b;
        end
        if (step & valid_q[0]) begin
            part0_q <= $signed(a_q) * $signed({1'b0, b_q[Q0-1:0]});
            part1_q <= $signed(a_q) * $signed({1'b0, b_q[LOW-1:Q0]});
            part2_q <= $signed(a_q) * $signed({1'b0, b_q[LOW+Q2-1:LOW]});
            part3_q <= $signed(a_q) * $signed(b_q[B_WIDTH-1:LOW+Q2]);
        end
        if (step & valid_q[1]) begin
            low_q  <= {part1_q, {Q0{1'b0}}} + {{Q1{part0_q[A_WIDTH+Q0-1]}}, part0_q};
            high_q <= {part3_q, {Q2{1'b0}}} + {{Q3{part2_q[A_WIDTH+Q2-1]}}, part2_q};
        end
        if (step & valid_q[2]) o_p <= {high_q, {LOW{1'b0}}} + {{HIGH{low_q[A_WIDTH+LOW-1]}}, low_q};
    end

endmodule

`default_nettype wire
