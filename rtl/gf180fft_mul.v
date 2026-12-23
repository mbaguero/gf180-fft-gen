// Signed multiplier with registered inputs and a registered product.
//
// The array multiplier sits alone between two register stages, because it is
// the longest logic path in the FFT datapath. Latency is two clocks, and a new
// pair of operands is accepted on every clock.
`default_nettype none

module gf180fft_mul #(
    parameter A_WIDTH = 16,
    parameter B_WIDTH = 16
) (
    input  wire                              clk,
    input  wire                              rst,
    input  wire                              i_valid,
    input  wire signed [A_WIDTH-1:0]         i_a,
    input  wire signed [B_WIDTH-1:0]         i_b,
    output reg                               o_valid,
    output reg  signed [A_WIDTH+B_WIDTH-1:0] o_p
);

    reg                      valid_q;
    reg signed [A_WIDTH-1:0] a_q;
    reg signed [B_WIDTH-1:0] b_q;

    // Only the valid flags are reset. Data registers are free-running.
    always @(posedge clk) begin
        if (rst) begin
            valid_q <= 1'b0;
            o_valid <= 1'b0;
        end else begin
            valid_q <= i_valid;
            o_valid <= valid_q;
        end
    end

    always @(posedge clk) begin
        a_q <= i_a;
        b_q <= i_b;
        o_p <= a_q * b_q;
    end

endmodule

`default_nettype wire
