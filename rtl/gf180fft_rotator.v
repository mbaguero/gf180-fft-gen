// Complex multiplier that applies a repeating table of twiddle factors.
//
// The table lives outside this module and starts with 1.0. `o_index` selects the
// factor for the sample after the one on the inputs, and the table must answer in
// the same clock. Factors have length 1 and two integer bits, so 1.0 is exact.
// Results are rounded half to even and saturated. Latency is six clocks.
//
// The two results share a product, so three multipliers do the work of four:
//
//   re * w_re - im * w_im = (re + im) * w_re - im * (w_im + w_re)
//   re * w_im + im * w_re = (re + im) * w_re + re * (w_im - w_re)
//
// Input and output use ready/valid handshakes, and so do the steps inside. A
// step waits only when it holds a result that the next one can't take yet. A
// new sample waits until the last step moves, so that `i_ready` depends on
// `o_ready` through a single gate. Any gaps between samples still close.
`default_nettype none

module gf180fft_rotator #(
    parameter WIDTH         = 16,
    parameter TWIDDLE_WIDTH = 16,
    parameter INDEX_WIDTH   = 6
) (
    input  wire                     clk,
    input  wire                     rst,
    input  wire                     i_valid,
    output wire                     i_ready,
    input  wire [WIDTH-1:0]         i_re,
    input  wire [WIDTH-1:0]         i_im,
    output reg  [INDEX_WIDTH-1:0]   o_index,
    input  wire [TWIDDLE_WIDTH-1:0] i_w_re,
    input  wire [TWIDDLE_WIDTH-1:0] i_w_im,
    output reg                      o_valid,
    input  wire                     o_ready,
    output reg  [WIDTH-1:0]         o_re,
    output reg  [WIDTH-1:0]         o_im
);

    localparam PRODUCT  = WIDTH + TWIDDLE_WIDTH;
    localparam FRACTION = TWIDDLE_WIDTH - 2;
    // The parts of a factor add up to less than 1.5, so two integer bits still
    // hold their sum and difference. For the same reason, the exact results are
    // less than twice as large as a sample can be. Their sign is at this bit, and
    // the products' bits above it make no difference.
    localparam TOP      = WIDTH + FRACTION;

    reg                sum_valid;
    wire               clamp_ready = ~o_valid | o_ready;
    wire               sum_ready   = ~sum_valid | clamp_ready;
    wire               take        = i_valid & i_ready;
    wire [2:0]         product_ready;
    wire [2:0]         product_valid;
    wire [PRODUCT:0]   shared;
    wire [PRODUCT-1:0] im_part, re_part;

    // Each sum is kept as the part above the binary point, still without the
    // carry from below, and what the fraction does to it: its carry, the bit
    // worth one half, and whether anything follows that bit. This way no carry
    // crosses the whole word in one clock.
    reg  [WIDTH:0]     whole_re, whole_im;
    reg                carry_re, carry_im;
    reg                half_re, half_im;
    reg                rest_re, rest_im;

    // The multipliers always move together. Whenever the last step can move, so
    // can every step before it, so this one signal stands in for theirs. It
    // keeps the path from o_ready to i_ready short.
    assign i_ready = clamp_ready;
    wire   unused  = &{1'b0, product_ready, shared[PRODUCT:TOP+1], im_part[PRODUCT-1:TOP+1], re_part[PRODUCT-1:TOP+1]};

    // The factor for the sample on the inputs. It was looked up while the sample
    // before it was there, so a large table has a whole clock to answer.
    reg  [TWIDDLE_WIDTH-1:0] w_re, w_im;
    wire [WIDTH:0]           i_sum  = {i_re[WIDTH-1], i_re} + {i_im[WIDTH-1], i_im};
    wire [TWIDDLE_WIDTH-1:0] w_sum  = w_im + w_re;
    wire [TWIDDLE_WIDTH-1:0] w_diff = w_im - w_re;

    gf180fft_mul #(.A_WIDTH(WIDTH + 1), .B_WIDTH(TWIDDLE_WIDTH)) u_shared (
        .clk(clk), .rst(rst), .i_valid(take), .i_a(i_sum), .i_b(w_re), .o_valid(product_valid[0]),
        .i_ready(product_ready[0]), .o_ready(sum_ready), .o_p(shared));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_im_part (
        .clk(clk), .rst(rst), .i_valid(take), .i_a(i_im), .i_b(w_sum), .o_valid(product_valid[1]),
        .i_ready(product_ready[1]), .o_ready(sum_ready), .o_p(im_part));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_re_part (
        .clk(clk), .rst(rst), .i_valid(take), .i_a(i_re), .i_b(w_diff), .o_valid(product_valid[2]),
        .i_ready(product_ready[2]), .o_ready(sum_ready), .o_p(re_part));

    wire [FRACTION:0] below_re = {1'b0, shared[FRACTION-1:0]} + {1'b0, ~im_part[FRACTION-1:0]} + {{FRACTION{1'b0}}, 1'b1};
    wire [FRACTION:0] below_im = {1'b0, shared[FRACTION-1:0]} + {1'b0, re_part[FRACTION-1:0]};

    wire [WIDTH-1:0]  result_re, result_im;
    gf180fft_round #(.WIDTH(WIDTH)) u_round_re (
        .i_whole(whole_re), .i_carry(carry_re), .i_half(half_re), .i_rest(rest_re), .o_result(result_re));
    gf180fft_round #(.WIDTH(WIDTH)) u_round_im (
        .i_whole(whole_im), .i_carry(carry_im), .i_half(half_im), .i_rest(rest_im), .o_result(result_im));

    always @(posedge clk) begin
        if (rst) begin
            o_index   <= {{(INDEX_WIDTH - 1){1'b0}}, 1'b1};
            w_re      <= {2'b01, {FRACTION{1'b0}}};
            w_im      <= {TWIDDLE_WIDTH{1'b0}};
            sum_valid <= 1'b0;
            o_valid   <= 1'b0;
        end else begin
            if (take) begin
                o_index <= o_index + {{(INDEX_WIDTH - 1){1'b0}}, 1'b1};
                w_re    <= i_w_re;
                w_im    <= i_w_im;
            end
            if (sum_ready)   sum_valid <= &product_valid;
            if (clamp_ready) o_valid   <= sum_valid;
        end
    end

    always @(posedge clk) begin
        if (sum_ready & (&product_valid)) begin
            whole_re <= shared[TOP:FRACTION] + ~im_part[TOP:FRACTION];
            whole_im <= shared[TOP:FRACTION] + re_part[TOP:FRACTION];
            {carry_re, half_re} <= below_re[FRACTION:FRACTION-1];
            {carry_im, half_im} <= below_im[FRACTION:FRACTION-1];
            rest_re  <= |below_re[FRACTION-2:0];
            rest_im  <= |below_im[FRACTION-2:0];
        end
        if (clamp_ready & sum_valid) begin
            o_re <= result_re;
            o_im <= result_im;
        end
    end

endmodule

`default_nettype wire
