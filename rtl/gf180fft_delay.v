// Shift register that moves only when `en` is high.
//
// Every WORDS_PER_GATE words have a copy of `en`, and with it a clock gate, of
// their own. A single gate for a long delay line would need a clock tree deeper
// than that of any other register, and the clock would reach all the others
// through long chains of delay buffers.
`default_nettype none

module gf180fft_delay #(
    parameter WIDTH = 32,
    parameter DEPTH = 32
) (
    input  wire             clk,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    output wire [WIDTH-1:0] o_data
);

    localparam WORDS_PER_GATE = 64;

    reg  [WIDTH*DEPTH-1:0]     shift;
    wire [WIDTH*(DEPTH+1)-1:0] words = {shift, i_data};

    genvar first;
    generate
        for (first = 0; first < DEPTH; first = first + WORDS_PER_GATE) begin : g_part
            localparam BITS = WIDTH * (DEPTH - first < WORDS_PER_GATE ? DEPTH - first : WORDS_PER_GATE);
            wire part_en;
            gf180fft_enable u_enable (.i_en(en), .o_en(part_en));
            always @(posedge clk) if (part_en) shift[WIDTH*first +: BITS] <= words[WIDTH*first +: BITS];
        end
    endgenerate

    assign o_data = words[WIDTH*(DEPTH+1)-1 -: WIDTH];

endmodule

`default_nettype wire
