// One radix-2 butterfly column with single-path delay feedback.
//
// Samples arrive in blocks of 2*DEPTH. The first half of a block is stored in
// the delay line. The second half meets it in the butterfly: the sum leaves at
// once, and the difference takes the stored sample's place and leaves while the
// next block arrives. Both results are halved, rounded half to even, and
// saturated.
//
// With ROTATE set, every second block multiplies its second half by -j first,
// which only swaps the real and imaginary parts and one add with a subtract.
//
// Input and output use ready/valid handshakes. The column advances only when a
// sample moves in, so gaps and stalls are harmless. Output starts once the
// delay line holds real data.
`default_nettype none

module gf180fft_butterfly #(
    parameter WIDTH      = 16,
    parameter LOG2_DEPTH = 5,
    parameter ROTATE     = 0
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             i_valid,
    output wire             i_ready,
    input  wire [WIDTH-1:0] i_re,
    input  wire [WIDTH-1:0] i_im,
    output wire             o_valid,
    input  wire             o_ready,
    output wire [WIDTH-1:0] o_re,
    output wire [WIDTH-1:0] o_im
);

    localparam COUNT_WIDTH = LOG2_DEPTH + 1 + ROTATE;

    reg  [COUNT_WIDTH-1:0] count;
    reg                    primed;
    wire                   take        = i_valid & i_ready;
    wire                   second_half = count[LOG2_DEPTH];
    wire                   turn        = (ROTATE != 0) && count[COUNT_WIDTH-1];

    wire [WIDTH-1:0] a_re, a_im;
    wire [WIDTH-1:0] b_re = turn ? i_im : i_re;
    wire [WIDTH-1:0] b_im = turn ? i_re : i_im;

    function [WIDTH:0] add(input [WIDTH-1:0] a, input [WIDTH-1:0] b, input subtract);
        add = {a[WIDTH-1], a} + ({b[WIDTH-1], b} ^ {(WIDTH + 1){subtract}}) + {{WIDTH{1'b0}}, subtract};
    endfunction

    // Halve and round half to even. The only result that does not fit is one
    // above the largest value, so rounding up is suppressed there.
    function [WIDTH-1:0] halve(input [WIDTH:0] x);
        halve = x[WIDTH:1] + {{(WIDTH - 1){1'b0}}, x[0] & x[1] & ~(~x[WIDTH] & (&x[WIDTH-1:1]))};
    endfunction

    wire [WIDTH-1:0] sum_re  = halve(add(a_re, b_re, 1'b0));
    wire [WIDTH-1:0] sum_im  = halve(add(a_im, b_im, turn));
    wire [WIDTH-1:0] diff_re = halve(add(a_re, b_re, 1'b1));
    wire [WIDTH-1:0] diff_im = halve(add(a_im, b_im, ~turn));

    gf180fft_delay #(
        .WIDTH(2 * WIDTH),
        .DEPTH(1 << LOG2_DEPTH)
    ) u_delay (
        .clk   (clk),
        .en    (take),
        .i_data(second_half ? {diff_re, diff_im} : {i_re, i_im}),
        .o_data({a_re, a_im})
    );

    always @(posedge clk) begin
        if (rst) begin
            count  <= {COUNT_WIDTH{1'b0}};
            primed <= 1'b0;
        end else if (take) begin
            count  <= count + {{(COUNT_WIDTH - 1){1'b0}}, 1'b1};
            primed <= primed | second_half;
        end
    end

    gf180fft_slice #(
        .WIDTH(2 * WIDTH)
    ) u_output (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid & (primed | second_half)),
        .i_ready(i_ready),
        .i_data (second_half ? {sum_re, sum_im} : {a_re, a_im}),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_data ({o_re, o_im})
    );

endmodule

`default_nettype wire
