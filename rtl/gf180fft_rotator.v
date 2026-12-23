// Complex multiplier that applies a repeating table of twiddle factors.
//
// `o_index` selects the factor for the sample on the inputs. The table lives
// outside this module and must answer in the same clock. Factors have two
// integer bits, so 1.0 is exact. Products are rounded half to even and
// saturated. Latency is five clocks.
//
// Input and output use ready/valid handshakes, and so do the steps inside. A
// step waits only when it holds a result that the next one can't take yet.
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

    reg                sum_valid;
    wire               clamp_ready = ~o_valid | o_ready;
    wire               sum_ready   = ~sum_valid | clamp_ready;
    wire [3:0]         product_ready;
    wire [3:0]         product_valid;
    wire [PRODUCT-1:0] re_re, im_im, re_im, im_re;
    reg  [PRODUCT:0]   sum_re, sum_im;

    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_re_re (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_re), .i_b(i_w_re), .o_valid(product_valid[0]),
        .i_ready(product_ready[0]), .o_ready(sum_ready), .o_p(re_re));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_im_im (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_im), .i_b(i_w_im), .o_valid(product_valid[1]),
        .i_ready(product_ready[1]), .o_ready(sum_ready), .o_p(im_im));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_re_im (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_re), .i_b(i_w_im), .o_valid(product_valid[2]),
        .i_ready(product_ready[2]), .o_ready(sum_ready), .o_p(re_im));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_im_re (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_im), .i_b(i_w_re), .o_valid(product_valid[3]),
        .i_ready(product_ready[3]), .o_ready(sum_ready), .o_p(im_re));

    // The four multipliers always move together.
    assign i_ready = &product_ready;

    // Drop the fraction bits, rounding half to even.
    function [WIDTH+2:0] round(input [PRODUCT:0] x);
        round = x[PRODUCT:FRACTION]
              + {{(WIDTH + 2){1'b0}}, x[FRACTION-1] & (x[FRACTION] | (|x[FRACTION-2:0]))};
    endfunction

    // Drop the integer bits above the output width, saturating if they matter.
    function [WIDTH-1:0] clamp(input [WIDTH+2:0] x);
        clamp = (x[WIDTH+2:WIDTH-1] == {4{x[WIDTH+2]}}) ? x[WIDTH-1:0]
                                                        : {x[WIDTH+2], {(WIDTH - 1){~x[WIDTH+2]}}};
    endfunction

    always @(posedge clk) begin
        if (rst) begin
            o_index   <= {INDEX_WIDTH{1'b0}};
            sum_valid <= 1'b0;
            o_valid   <= 1'b0;
        end else begin
            if (i_valid & i_ready) o_index <= o_index + {{(INDEX_WIDTH - 1){1'b0}}, 1'b1};
            if (sum_ready)   sum_valid <= &product_valid;
            if (clamp_ready) o_valid   <= sum_valid;
        end
    end

    always @(posedge clk) begin
        if (sum_ready) begin
            sum_re <= {re_re[PRODUCT-1], re_re} - {im_im[PRODUCT-1], im_im};
            sum_im <= {re_im[PRODUCT-1], re_im} + {im_re[PRODUCT-1], im_re};
        end
        if (clamp_ready) begin
            o_re <= clamp(round(sum_re));
            o_im <= clamp(round(sum_im));
        end
    end

endmodule

`default_nettype wire
