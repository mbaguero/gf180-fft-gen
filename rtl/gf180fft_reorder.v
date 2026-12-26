// Puts the FFT's bit-reversed results into natural order.
//
// Reversing an index swaps its first bit with its last, its second with its
// second to last, and so on. Each swap has a delay line of its own, as in
// Garrido, Grajal and Gustafsson, "Optimum circuits for bit reversal" (IEEE
// TCAS-II, 2011). Swapping bits HIGH and LOW of a sample's position in the
// frame moves the sample by 2**HIGH - 2**LOW places if the two bits differ. The
// delay line is exactly that long:
//
// - HIGH set and LOW clear: the sample must move earlier, so it skips the line.
// - HIGH clear and LOW set: it must move later, so it goes through twice. The
//   second time, it takes the place of the sample that skips.
// - Both the same: it goes through once, which only delays it like the frame.
//
// For 2**(A + B) points, where A is B or B + 1, the delay lines together hold
// (2**A - 1) * (2**B - 1) samples, which is less than one frame. That is the
// least possible, because one sample has to move that many places earlier.
//
// Input and output use ready/valid handshakes. The delay lines advance only
// when a sample moves in, so gaps and stalls are harmless. Output starts once
// they are full, and their last samples leave only as more arrive. The register
// at the end adds one clock.
`default_nettype none

module gf180fft_reorder #(
    parameter WIDTH       = 16,
    parameter LOG2_POINTS = 6,
    parameter LATCHES     = 1 // make long delay lines of latches
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             i_valid,
    output wire             i_ready,
    input  wire [WIDTH-1:0] i_re,
    input  wire [WIDTH-1:0] i_im,
    output wire             o_valid,
    input  wire             o_ready,
    output wire [WIDTH-1:0] o_re,
    output wire [WIDTH-1:0] o_im
);

    localparam SWAPS = LOG2_POINTS / 2;
    localparam DELAY = ((1 << (LOG2_POINTS - SWAPS)) - 1) * ((1 << SWAPS) - 1);
    localparam [LOG2_POINTS-1:0] LAST = DELAY[LOG2_POINTS-1:0] - 1'b1;

    reg  [LOG2_POINTS-1:0] count; // position in the frame of the sample on the input
    reg                    primed;
    wire                   take = i_valid & i_ready;

    always @(posedge clk) begin
        if (rst) begin
            count  <= {LOG2_POINTS{1'b0}};
            primed <= 1'b0;
        end else if (take) begin
            count  <= count + {{(LOG2_POINTS - 1){1'b0}}, 1'b1};
            primed <= primed | (count == LAST);
        end
    end

    wire [2*WIDTH-1:0] ordered;

    genvar swap;
    generate
        for (swap = 0; swap < SWAPS; swap = swap + 1) begin : g_swap
            localparam LOW  = swap;
            localparam HIGH = LOG2_POINTS - 1 - swap;
            // The swaps before this one delay the frame, so this one sees an
            // earlier position than `count`. The delay is 1 - 2**LOW plus a
            // multiple of 2**(HIGH + 1), and these bits don't see the multiple.
            localparam [HIGH:0] ONE    = {{HIGH{1'b0}}, 1'b1};
            localparam [HIGH:0] OFFSET = (ONE << LOW) - ONE;

            wire [HIGH:0]      position = count[HIGH:0] + OFFSET;
            wire               skip     = (position & ((ONE << HIGH) | (ONE << LOW))) == (ONE << HIGH);
            wire [2*WIDTH-1:0] in, stored;
            wire [2*WIDTH-1:0] out = skip ? in : stored;

            if (swap == 0) begin : g_first
                assign in = {i_re, i_im};
            end else begin : g_later
                assign in = g_swap[swap-1].out;
            end

            gf180fft_delay #(
                .WIDTH  (2 * WIDTH),
                .DEPTH  ((1 << HIGH) - (1 << LOW)),
                .LATCHES(LATCHES)
            ) u_delay (
                .clk   (clk),
                .rst   (rst),
                .en    (take),
                .i_data(skip ? stored : in),
                .o_data(stored)
            );
        end
    endgenerate

    assign ordered = g_swap[SWAPS-1].out;

    gf180fft_slice #(
        .WIDTH(2 * WIDTH)
    ) u_output (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid & primed),
        .i_ready(i_ready),
        .i_data (ordered),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_data ({o_re, o_im})
    );

endmodule

`default_nettype wire
