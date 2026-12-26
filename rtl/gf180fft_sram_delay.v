// Delay line that moves only when `en` is high, stored in SRAM macros.
//
// Once DEPTH words have been accepted since the last reset, `o_data` is the
// same in every clock as that of `gf180fft_delay`. Before that, nothing is
// promised about it. Reset drops the words held and any that arrive during it.
// It is needed before the first use, because the macros must see a clock
// without an access before their first one.
//
// The macros do one read or one write per clock, but a delay line needs both.
// So words are stored in pairs, and accepted words alternate:
//
// - The first word of a pair waits in `first` while an older pair is read.
// - The second word is written together with the first, in the place that the
//   read has just freed. One address counter therefore serves both.
//
// Nothing relies on a macro's output after the clock that follows a read. In
// that clock the pair moves on into registers, even while `en` is low, and no
// logic comes before them except one multiplexer. `kept_second` is free by
// then, because its last word has moved to `out`.
//
// The macros can be far from the logic around the delay line. So a word waits in
// a register before it goes to them, and leaves an even DEPTH through another.
`default_nettype none

module gf180fft_sram_delay #(
    parameter WIDTH = 32,
    parameter DEPTH = 128 // 5 to 516
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    output wire [WIDTH-1:0] o_data
);

    // The rest is outside the memory: one word at the input, two in the middle,
    // and one more at the output if DEPTH is even.
    localparam PAIRS        = (DEPTH - 3) / 2;
    localparam ADDRESS_BITS = PAIRS <= 64 ? 6 : PAIRS <= 128 ? 7 : 8;
    localparam [ADDRESS_BITS-1:0] LAST = PAIRS[ADDRESS_BITS-1:0] - 1'b1;

    // No such module exists, so every tool stops here with this name.
    generate
        if (DEPTH < 5 || DEPTH > 516) begin : g_refuse
            gf180fft_sram_delay_needs_a_DEPTH_from_5_to_516 u_error ();
        end
    endgenerate

    reg [WIDTH-1:0] in, out;
    always @(posedge clk) if (en) in <= i_data;

    generate
        if (DEPTH % 2 == 0) begin : g_even
            reg [WIDTH-1:0] held;
            always @(posedge clk) if (en) held <= out;
            assign o_data = held;
        end else begin : g_odd
            assign o_data = out;
        end
    endgenerate

    reg                    second; // `in` is the second word of its pair
    reg [ADDRESS_BITS-1:0] pair;   // where the next pair is read, then written
    reg                    full;   // every place holds a pair written since reset
    reg                    fresh;  // the last clock was a read
    wire                   read  = ~rst & en & ~second & full;
    wire                   write = ~rst & en & second;

    always @(posedge clk) begin
        if (rst) begin
            second <= 1'b0;
            pair   <= {ADDRESS_BITS{1'b0}};
            full   <= 1'b0;
            fresh  <= 1'b0;
        end else begin
            fresh <= read;
            if (en) second <= ~second;
            if (write) begin
                pair <= pair == LAST ? {ADDRESS_BITS{1'b0}} : pair + 1'b1;
                full <= full | (pair == LAST);
            end
        end
    end

    reg  [WIDTH-1:0] first, kept_first, kept_second;
    wire [WIDTH-1:0] read_first, read_second;

    gf180fft_sram #(
        .WIDTH       (2 * WIDTH),
        .ADDRESS_BITS(ADDRESS_BITS)
    ) u_memory (
        .clk   (clk),
        .read  (read),
        .write (write),
        .addr  (pair),
        .i_data({first, in}),
        .o_data({read_first, read_second})
    );

    always @(posedge clk) begin
        if (en) first <= in;
        if (fresh) begin
            kept_first  <= read_first;
            kept_second <= read_second;
        end
        if (en) out <= ~second ? kept_second : fresh ? read_first : kept_first;
    end

endmodule

`default_nettype wire
