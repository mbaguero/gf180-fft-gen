// Last step of a complex multiplication: round to an integer and saturate.
//
// The value to round is a sum of four parts. `i_whole` is its integer part, but
// without `i_carry`, the carry that the fraction sends up. `i_half` is the first
// bit of the fraction, worth one half, and `i_rest` says whether any other bit
// of it is set. A value halfway between two integers goes to the even one.
//
// There are no registers in here.
`default_nettype none

module gf180fft_round #(
    parameter WIDTH = 16
) (
    input  wire [WIDTH:0]   i_whole,
    input  wire             i_carry,
    input  wire             i_half,
    input  wire             i_rest,
    output wire [WIDTH-1:0] o_result
);

    // Adding the bit worth one half rounds a tie up, and clearing the last bit
    // then gives the even one of the two integers.
    wire [WIDTH-1:0] up   = i_whole[WIDTH-1:0] + {{(WIDTH - 1){1'b0}}, i_carry} + {{(WIDTH - 1){1'b0}}, i_half};
    wire [WIDTH-1:0] even = {up[WIDTH-1:1], up[0] & (i_rest | ~i_half)};

    // The result fits if its top two bits agree. Whether a carry reaches them
    // follows from the bits below, which is faster than waiting for the adder.
    wire       reaches = &i_whole[WIDTH-2:1] & (i_whole[0] ? i_carry | i_half : i_carry & i_half);
    wire [1:0] top     = i_whole[WIDTH:WIDTH-1] + {1'b0, reaches};

    assign o_result = (top[1] == top[0]) ? even : {i_whole[WIDTH], {(WIDTH - 1){~i_whole[WIDTH]}}};

endmodule

`default_nettype wire
