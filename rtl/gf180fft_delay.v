// Delay line that moves only when `en` is high.
//
// Lines of 16 words or more are made of latches, and shorter ones are shift
// registers. That takes the least area. With LATCHES at 0, every line is a shift
// register.
//
// In a shift register, every WORDS_PER_GATE words have a copy of `en`, and with
// it a clock gate, of their own. A single gate for a long line would need a clock
// tree deeper than that of any other register, and the clock would reach all the
// others through long chains of delay buffers.
`default_nettype none

module gf180fft_delay #(
    parameter WIDTH   = 32,
    parameter DEPTH   = 32,
    parameter LATCHES = 1
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    output wire [WIDTH-1:0] o_data
);

    localparam WORDS_PER_GATE = 64;

    genvar first;
    generate
        if (LATCHES != 0 && DEPTH >= 16) begin : g_latches
            gf180fft_latch_delay #(
                .WIDTH(WIDTH),
                .DEPTH(DEPTH)
            ) u_line (
                .clk   (clk),
                .rst   (rst),
                .en    (en),
                .i_data(i_data),
                .o_data(o_data)
            );
        end else begin : g_registers
            reg  [WIDTH*DEPTH-1:0]     shift;
            wire [WIDTH*(DEPTH+1)-1:0] words  = {shift, i_data};
            wire                       unused = &{1'b0, rst};

            for (first = 0; first < DEPTH; first = first + WORDS_PER_GATE) begin : g_part
                localparam BITS = WIDTH * (DEPTH - first < WORDS_PER_GATE ? DEPTH - first : WORDS_PER_GATE);
                wire part_en;
                gf180fft_enable u_enable (.i_en(en), .o_en(part_en));
                always @(posedge clk) if (part_en) shift[WIDTH*first +: BITS] <= words[WIDTH*first +: BITS];
            end

            assign o_data = words[WIDTH*(DEPTH+1)-1 -: WIDTH];
        end
    endgenerate

endmodule

`default_nettype wire
