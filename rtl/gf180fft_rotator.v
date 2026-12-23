// Complex multiplier that applies a repeating table of twiddle factors.
//
// `o_index` selects the factor for the sample on the inputs. The table lives
// outside this module and must answer in the same clock. Factors have two
// integer bits, so 1.0 is exact. Products are rounded half to even and
// saturated. Latency is five clocks.
`default_nettype none

module gf180fft_rotator #(
    parameter WIDTH         = 16,
    parameter TWIDDLE_WIDTH = 16,
    parameter INDEX_WIDTH   = 6
) (
    input  wire                     clk,
    input  wire                     rst,
    input  wire                     i_valid,
    input  wire [WIDTH-1:0]         i_re,
    input  wire [WIDTH-1:0]         i_im,
    output reg  [INDEX_WIDTH-1:0]   o_index,
    input  wire [TWIDDLE_WIDTH-1:0] i_w_re,
    input  wire [TWIDDLE_WIDTH-1:0] i_w_im,
    output reg                      o_valid,
    output reg  [WIDTH-1:0]         o_re,
    output reg  [WIDTH-1:0]         o_im
);

    localparam PRODUCT  = WIDTH + TWIDDLE_WIDTH;
    localparam FRACTION = TWIDDLE_WIDTH - 2;

    wire [3:0]         product_valid;
    wire [PRODUCT-1:0] re_re, im_im, re_im, im_re;
    reg                sum_valid;
    reg  [PRODUCT:0]   sum_re, sum_im;

    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_re_re (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_re), .i_b(i_w_re), .o_valid(product_valid[0]), .o_p(re_re));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_im_im (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_im), .i_b(i_w_im), .o_valid(product_valid[1]), .o_p(im_im));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_re_im (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_re), .i_b(i_w_im), .o_valid(product_valid[2]), .o_p(re_im));
    gf180fft_mul #(.A_WIDTH(WIDTH), .B_WIDTH(TWIDDLE_WIDTH)) u_im_re (
        .clk(clk), .rst(rst), .i_valid(i_valid), .i_a(i_im), .i_b(i_w_re), .o_valid(product_valid[3]), .o_p(im_re));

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
            if (i_valid) o_index <= o_index + {{(INDEX_WIDTH - 1){1'b0}}, 1'b1};
            sum_valid <= &product_valid;
            o_valid   <= sum_valid;
        end
    end

    always @(posedge clk) begin
        sum_re <= {re_re[PRODUCT-1], re_re} - {im_im[PRODUCT-1], im_im};
        sum_im <= {re_im[PRODUCT-1], re_im} + {im_re[PRODUCT-1], im_re};
        o_re   <= clamp(round(sum_re));
        o_im   <= clamp(round(sum_im));
    end

endmodule

`default_nettype wire
