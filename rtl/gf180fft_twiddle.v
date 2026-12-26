// Twiddle factors for a rotator, in the order of its samples.
//
// A block has as many samples as a full turn has steps, 2**INDEX_WIDTH. Sample
// n of its four quarters needs a turn by 0, 2n, n and 3n steps, clockwise. The
// cosine and sine of such an angle are those of an angle of at most an eighth of
// a turn, but for their order and signs. So the table, which lives outside this
// module, holds nothing else. `o_entry` is the angle in steps, and the table must
// answer in the same clock.
//
// `o_re` and `o_im` belong to the sample on the rotator's inputs. `i_next` says
// that the rotator takes that sample. A factor needs three clocks: one for its
// angle, one for the table, and one for order and signs. The factors of the next
// two samples are therefore on their way already.
`default_nettype none

module gf180fft_twiddle #(
    parameter WIDTH       = 16,
    parameter INDEX_WIDTH = 6
) (
    input  wire                   clk,
    input  wire                   rst,
    input  wire                   i_next,
    output reg  [INDEX_WIDTH-3:0] o_entry,
    input  wire [WIDTH-1:0]       i_cos,
    input  wire [WIDTH-1:0]       i_sin,
    output wire [WIDTH-1:0]       o_re,
    output wire [WIDTH-1:0]       o_im
);

    localparam REST = INDEX_WIDTH - 2;

    // The angle, as quarters of a turn and the steps beyond them. Quarter 1 of the
    // block turns twice as fast as quarter 2, and quarter 3 as fast as those two
    // together. Quarter 0 doesn't turn.
    reg  [INDEX_WIDTH-1:0] index;
    wire [INDEX_WIDTH-1:0] once  = index[REST+1] ? {2'b00, index[REST-1:0]} : {INDEX_WIDTH{1'b0}};
    wire [INDEX_WIDTH-1:0] twice = index[REST] ? {1'b0, index[REST-1:0], 1'b0} : {INDEX_WIDTH{1'b0}};
    wire [1:0]             quarters; // never 3
    wire [REST-1:0]        rest;
    assign {quarters, rest} = once + twice;

    // Beyond an eighth of a turn, count the steps that are left to the next
    // quarter. The cosine is then the sine of these, and the other way round.
    wire                   back = rest[REST-1];

    // The table's last answer. The flags say how to use it, and those that end in
    // `_next` belong to the answer that the table is giving now.
    reg                    swap_next, minus_re_next, minus_im_next;
    reg                    swap, minus_re, minus_im;
    reg  [WIDTH-1:0]       cosine, sine;
    wire [WIDTH-1:0]       size_re = swap ? sine : cosine;
    wire [WIDTH-1:0]       size_im = swap ? cosine : sine;
    assign o_re = minus_re ? -size_re : size_re;
    assign o_im = minus_im ? -size_im : size_im;

    // The first two factors of a block are 1.0, so a reset puts them on their way.
    always @(posedge clk) begin
        if (rst) begin
            index         <= {{REST{1'b0}}, 2'd2};
            o_entry       <= {REST{1'b0}};
            swap_next     <= 1'b0;
            minus_re_next <= 1'b0;
            minus_im_next <= 1'b0;
            cosine        <= {2'b01, {(WIDTH - 2){1'b0}}};
            sine          <= {WIDTH{1'b0}};
            swap          <= 1'b0;
            minus_re      <= 1'b0;
            minus_im      <= 1'b0;
        end else if (i_next) begin
            index         <= index + {{(INDEX_WIDTH - 1){1'b0}}, 1'b1};
            o_entry       <= back ? -rest : rest;
            swap_next     <= back ^ quarters[0];
            minus_re_next <= quarters != 2'd0;
            minus_im_next <= quarters != 2'd2;
            cosine        <= i_cos;
            sine          <= i_sin;
            swap          <= swap_next;
            minus_re      <= minus_re_next;
            minus_im      <= minus_im_next;
        end
    end

endmodule

`default_nettype wire
