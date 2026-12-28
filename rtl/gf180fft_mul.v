// Pipelined signed multiplier.
//
// Clock 1 registers the operands. Clock 2 multiplies each half of i_a by each
// quarter of i_b. Clock 3 adds the four partial products of each half of i_b,
// and clock 4 adds the two sums. Splitting the multiplication keeps carries
// short, so each stage stays well inside a 25 ns clock at the slow corner.
// Latency is four clocks, and new operands are accepted every clock.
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
    parameter B_WIDTH = 16,
    parameter FAST    = 0 // 1 for a fast clock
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

    // The halves of i_a, the halves of i_b, and the quarters of i_b.
    localparam A0   = A_WIDTH / 2;
    localparam A1   = A_WIDTH - A0;
    localparam LOW  = B_WIDTH / 2;
    localparam HIGH = B_WIDTH - LOW;
    localparam B0   = LOW / 2;
    localparam B1   = LOW - B0;
    localparam B2   = HIGH / 2;
    localparam B3   = HIGH - B2;
    localparam COPY = FAST != 0 || A_WIDTH + B_WIDTH > 40;

    reg [2:0]              valid_q;
    reg [A_WIDTH-1:0]      a_q;
    reg [B_WIDTH-1:0]      b_q;
    // The first digit is the half of i_a, the second one the quarter of i_b.
    reg [A0+B0-1:0]        part00_q;
    reg [A0+B1-1:0]        part01_q;
    reg [A0+B2-1:0]        part02_q;
    reg [A0+B3-1:0]        part03_q;
    reg [A1+B0-1:0]        part10_q;
    reg [A1+B1-1:0]        part11_q;
    reg [A1+B2-1:0]        part12_q;
    reg [A1+B3-1:0]        part13_q;
    reg [A_WIDTH+LOW-1:0]  low_q;
    reg [A_WIDTH+HIGH-1:0] high_q;

    wire step = ~o_valid | o_ready;
    wire load = step & i_valid;
    assign i_ready = step;

    // Every bit of an operand takes part in four partial products. In a wide
    // multiplier, or for a fast clock, that is so much load that it makes these
    // registers slow. A second copy then takes half of it. The copy is inverted,
    // because synthesis would merge two equal ones.
    wire [A_WIDTH-1:0] a_copy; // for the upper half of i_b
    wire [B_WIDTH-1:0] b_copy; // for the upper half of i_a
    generate
        if (COPY) begin : g_copies
            reg [A_WIDTH-1:0] a_n;
            reg [B_WIDTH-1:0] b_n;
            always @(posedge clk) begin
                if (load) begin
                    a_n <= ~i_a;
                    b_n <= ~i_b;
                end
            end
            assign a_copy = ~a_n;
            assign b_copy = ~b_n;
        end else begin : g_no_copies
            assign a_copy = a_q;
            assign b_copy = b_q;
        end
    endgenerate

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
    // stop otherwise. Only the top half of i_a and the top quarter of i_b carry a
    // sign. The other parts get a leading zero where they meet one of those.
    always @(posedge clk) begin
        if (load) begin
            a_q <= i_a;
            b_q <= i_b;
        end
        if (step & valid_q[0]) begin
            part00_q <= a_q[A0-1:0] * b_q[B0-1:0];
            part01_q <= a_q[A0-1:0] * b_q[LOW-1:B0];
            part02_q <= a_copy[A0-1:0] * b_q[LOW+B2-1:LOW];
            part03_q <= $signed({1'b0, a_copy[A0-1:0]}) * $signed(b_q[B_WIDTH-1:LOW+B2]);
            part10_q <= $signed(a_q[A_WIDTH-1:A0]) * $signed({1'b0, b_copy[B0-1:0]});
            part11_q <= $signed(a_q[A_WIDTH-1:A0]) * $signed({1'b0, b_copy[LOW-1:B0]});
            part12_q <= $signed(a_copy[A_WIDTH-1:A0]) * $signed({1'b0, b_copy[LOW+B2-1:LOW]});
            part13_q <= $signed(a_copy[A_WIDTH-1:A0]) * $signed(b_copy[B_WIDTH-1:LOW+B2]);
        end
        // The two outer partial products don't overlap, so they are one number.
        if (step & valid_q[1]) begin
            low_q  <= {part11_q, part00_q} + {{A1{1'b0}}, part01_q, {B0{1'b0}}}
                    + {{B1{part10_q[A1+B0-1]}}, part10_q, {A0{1'b0}}};
            high_q <= {part13_q, part02_q} + {{A1{part03_q[A0+B3-1]}}, part03_q, {B2{1'b0}}}
                    + {{B3{part12_q[A1+B2-1]}}, part12_q, {A0{1'b0}}};
        end
        if (step & valid_q[2]) o_p <= {high_q, {LOW{1'b0}}} + {{HIGH{low_q[A_WIDTH+LOW-1]}}, low_q};
    end

endmodule

`default_nettype wire
