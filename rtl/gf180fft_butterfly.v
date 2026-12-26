// One radix-2 butterfly column with single-path delay feedback.
//
// Samples arrive in blocks of 2*DEPTH. The first half of a block is stored in
// the delay line. The second half meets it in the butterfly: the sum leaves at
// once, and the difference takes the stored sample's place and leaves while the
// next block arrives. Both are halved, rounded half to even, and saturated.
//
// With ROTATE set, every second block multiplies its second half by -j first,
// which only swaps the real and imaginary parts and one sum with a difference.
//
// Input and output use ready/valid handshakes. The column advances only when a
// sample moves in, so gaps and stalls are harmless. Output starts once the
// delay line holds real data. Latency is one clock.
`default_nettype none

module gf180fft_butterfly #(
    parameter WIDTH      = 16,
    parameter LOG2_DEPTH = 5,
    parameter ROTATE     = 0,
    parameter LATCHES    = 1 // make a long delay line of latches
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

    // The slowest paths start at the signals that choose between two samples or
    // two results, because each of them drives a whole word. So `turn` has two
    // copies, one of them inverted, to share the work. They are a clock late. That
    // doesn't matter, because only the second half of a block uses them, and `turn`
    // changes at the start of a block. So they need no reset either.
    reg                    turn_copy;
    reg                    straight;
    always @(posedge clk) begin
        turn_copy <= turn;
        straight  <= ~turn;
    end

    wire [WIDTH-1:0] a_re, a_im;
    wire [WIDTH-1:0] b_re = turn ? i_im : i_re;
    wire [WIDTH-1:0] b_im = turn_copy ? i_re : i_im;

    // An odd sum lies halfway between two results. Adding one rounds it up, and
    // clearing the last bit then gives the even one of the two. So the rounding
    // needs no carry chain of its own.
    function [WIDTH-1:0] half_sum(input [WIDTH-1:0] a, input [WIDTH-1:0] b);
        reg [WIDTH:0] x;
        begin
            x = {a[WIDTH-1], a} + {b[WIDTH-1], b} + {{WIDTH{1'b0}}, 1'b1};
            half_sum = {x[WIDTH:2], x[1] & x[0]};
        end
    endfunction

    // The largest difference rounds to one above the largest value, the only
    // result that does not fit. Finding it by its operands is faster than by the
    // sign of the result, which comes last.
    localparam [WIDTH-1:0] LARGEST = {1'b0, {(WIDTH - 1){1'b1}}};
    function [WIDTH-1:0] half_difference(input [WIDTH-1:0] a, input [WIDTH-1:0] b);
        reg [WIDTH:0] x;
        begin
            x = {a[WIDTH-1], a} - {b[WIDTH-1], b} + {{WIDTH{1'b0}}, 1'b1};
            half_difference = (a == LARGEST && b == ~LARGEST) ? LARGEST : {x[WIDTH:2], x[1] & x[0]};
        end
    endfunction

    wire [WIDTH-1:0] plus_re  = half_sum(a_re, b_re);
    wire [WIDTH-1:0] plus_im  = half_sum(a_im, b_im);
    wire [WIDTH-1:0] minus_re = half_difference(a_re, b_re);
    wire [WIDTH-1:0] minus_im = half_difference(a_im, b_im);

    // The imaginary part of -j*b is the real part of b with the opposite sign.
    wire [WIDTH-1:0] sum_im  = straight ? plus_im : minus_im;
    wire [WIDTH-1:0] diff_im = straight ? minus_im : plus_im;

    gf180fft_delay #(
        .WIDTH  (2 * WIDTH),
        .DEPTH  (1 << LOG2_DEPTH),
        .LATCHES(LATCHES)
    ) u_delay (
        .clk   (clk),
        .rst   (rst),
        .en    (take),
        .i_data(second_half ? {minus_re, diff_im} : {i_re, i_im}),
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
        .i_data (second_half ? {plus_re, sum_im} : {a_re, a_im}),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_data ({o_re, o_im})
    );

endmodule

`default_nettype wire
