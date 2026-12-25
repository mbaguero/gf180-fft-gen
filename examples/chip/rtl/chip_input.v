// Joins two transfers, the real and the imaginary part, into one sample.
`default_nettype none

module chip_input #(
    parameter WIDTH = 16
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             i_valid,
    output wire             i_ready,
    input  wire [WIDTH-1:0] i_data,
    output wire             o_valid,
    input  wire             o_ready,
    output reg  [WIDTH-1:0] o_re,
    output wire [WIDTH-1:0] o_im
);

    reg  have_re;
    wire half_valid;
    wire half_ready = ~have_re | o_ready;

    // This register keeps the logic inside away from the timing at the pins.
    gf180fft_slice #(.WIDTH(WIDTH)) u_slice (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid),
        .i_ready(i_ready),
        .i_data (i_data),
        .o_valid(half_valid),
        .o_ready(half_ready),
        .o_data (o_im)
    );

    assign o_valid = have_re & half_valid;

    always @(posedge clk) begin
        if (rst) have_re <= 1'b0;
        else if (half_valid & half_ready) have_re <= ~have_re;
        if (~have_re) o_re <= o_im;
    end

endmodule

`default_nettype wire
