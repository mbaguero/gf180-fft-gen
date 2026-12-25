// The example chip on a board, with another chip that gives it the ports of an
// FFT. So the test for an FFT's netlist can run on the whole chip.
//
// The other chip sends each sample in two halves and joins the halves of each
// result, as examples/chip/README.md describes. With TEST at 1 it asks for the
// self-test instead, and the signature arrives like a result.
//
// `chip_top` is the finished netlist, the template's Verilog, or chip_top.v.
`default_nettype none

module chip_bench #(
    parameter TEST = 0
) (
    input  wire        clk,
    input  wire        rst,
    input  wire        i_valid,
    output wire        i_ready,
    input  wire [15:0] i_re,
    input  wire [15:0] i_im,
    output wire        o_valid,
    input  wire        o_ready,
    output wire        o_first,
    output wire [15:0] o_re,
    output wire [15:0] o_im
);

    wire        clk_PAD   = clk;
    wire        rst_n_PAD = ~rst;
    wire [3:0]  input_PAD = {3'b0, TEST != 0};
    wire [37:0] bidir_PAD;
    wire [3:0]  analog_PAD;

    chip_top u_chip (
        .clk_PAD   (clk_PAD),
        .rst_n_PAD (rst_n_PAD),
        .input_PAD (input_PAD),
        .bidir_PAD (bidir_PAD),
        .analog_PAD(analog_PAD)
    );

    // The chip's outputs.
    wire        half_ready = bidir_PAD[17];
    wire [15:0] half       = bidir_PAD[33:18];
    wire        half_valid = bidir_PAD[34];
    wire        half_first = bidir_PAD[36];

    // Send the real half, then the imaginary half.
    reg sent_re;
    assign bidir_PAD[15:0] = sent_re ? i_im : i_re;
    assign bidir_PAD[16]   = i_valid;
    assign i_ready         = sent_re & half_ready;
    always @(posedge clk)
        if (rst) sent_re <= 1'b0;
        else if (i_valid & half_ready) sent_re <= ~sent_re;

    // Keep the real half until the imaginary half is there.
    reg        have_re, first;
    reg [15:0] re;
    wire       take = ~have_re | o_ready;
    assign bidir_PAD[35] = take;
    assign o_valid       = have_re & half_valid;
    assign o_first       = first & o_valid;
    assign o_re          = re;
    assign o_im          = half;
    always @(posedge clk) begin
        if (rst) have_re <= 1'b0;
        else if (half_valid & take) have_re <= ~have_re;
        if (~have_re) {first, re} <= {half_first, half};
    end

endmodule

// The pads, the fillers between them, and the ID cells, as far as they matter here.
module gf180mcu_fd_io__in_c (input wire PAD, input wire PU, input wire PD, output wire Y);
    assign Y = PAD;
endmodule

module gf180mcu_fd_io__in_s (input wire PAD, input wire PU, input wire PD, output wire Y);
    assign Y = PAD;
endmodule

module gf180mcu_fd_io__bi_24t (
    inout  wire PAD,
    input  wire A,
    input  wire OE,
    input  wire IE,
    input  wire CS,
    input  wire SL,
    input  wire PU,
    input  wire PD,
    output wire Y
);
    assign PAD = OE ? A : 1'bz;
    assign Y   = IE & PAD;
endmodule

module gf180mcu_fd_io__asig_5p0 (inout wire ASIG5V); endmodule
module gf180mcu_fd_io__dvdd; endmodule
module gf180mcu_fd_io__dvss; endmodule
module gf180mcu_fd_io__cor; endmodule
module gf180mcu_fd_io__fill1; endmodule
module gf180mcu_fd_io__fill5; endmodule
module gf180mcu_fd_io__fill10; endmodule
module gf180mcu_fd_io__fillnc; endmodule
module gf180mcu_ws_ip__qrcode_id; endmodule
module gf180mcu_ws_ip__shuttle_id; endmodule
module gf180mcu_ws_ip__project_id; endmodule
module gf180mcu_ws_ip__marker; endmodule
module gf180mcu_ws_ip__logo; endmodule

`default_nettype wire
