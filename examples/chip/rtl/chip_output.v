// Splits each result into two transfers, the real and then the imaginary part.
// `o_first` marks the real part of the first result of a frame.
`default_nettype none

module chip_output #(
    parameter WIDTH = 16
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             i_valid,
    output wire             i_ready,
    input  wire             i_first,
    input  wire [WIDTH-1:0] i_re,
    input  wire [WIDTH-1:0] i_im,
    output wire             o_valid,
    input  wire             o_ready,
    output wire             o_first,
    output wire [WIDTH-1:0] o_data
);

    reg  sent_re;
    wire half_ready;

    // The result waits outside until its second part has gone.
    assign i_ready = sent_re & half_ready;

    always @(posedge clk) begin
        if (rst) sent_re <= 1'b0;
        else if (i_valid & half_ready) sent_re <= ~sent_re;
    end

    // This register keeps the logic inside away from the timing at the pins.
    gf180fft_slice #(.WIDTH(WIDTH + 1)) u_slice (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid),
        .i_ready(half_ready),
        .i_data ({i_first & ~sent_re, sent_re ? i_im : i_re}),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_data ({o_first, o_data})
    );

endmodule

`default_nettype wire
