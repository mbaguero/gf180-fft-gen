// What `gf180fft_round` must do, written so that a solver can prove it.
//
// `result_ok` compares the result with the definition: take the integer below the
// value. Add one if the fraction is over a half, or if it is a half and the
// integer is odd. If that doesn't fit into WIDTH bits, take the closest number
// that does. It must hold for every input.
`default_nettype none

module round_proof #(
    parameter WIDTH = 16
) (
    input  wire [WIDTH:0] i_whole,
    input  wire           i_carry,
    input  wire           i_half,
    input  wire           i_rest,
    output wire           result_ok
);

    localparam signed [WIDTH+1:0] LARGEST  = (1 << (WIDTH - 1)) - 1;
    localparam signed [WIDTH+1:0] SMALLEST = -LARGEST - 1;

    wire [WIDTH-1:0] result;

    gf180fft_round #(
        .WIDTH(WIDTH)
    ) u_round (
        .i_whole (i_whole),
        .i_carry (i_carry),
        .i_half  (i_half),
        .i_rest  (i_rest),
        .o_result(result)
    );

    wire signed [WIDTH+1:0] below   = $signed(i_whole) + $signed({1'b0, i_carry});
    wire signed [WIDTH+1:0] nearest = below + $signed({1'b0, i_half & (i_rest | below[0])});
    wire signed [WIDTH+1:0] limited = nearest > LARGEST ? LARGEST : nearest < SMALLEST ? SMALLEST : nearest;

    assign result_ok = $signed(result) == limited;

endmodule

`default_nettype wire
