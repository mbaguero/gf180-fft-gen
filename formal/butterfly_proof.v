// What `gf180fft_butterfly` must do, written so that a solver can prove it.
//
// The solver chooses every input and the state at power-up. It must show that
// the three `*_ok` outputs are never low. They look only at the stage's ports:
//
// - `offers_ok`: a result is offered exactly when one is held. Each sample adds
//   one result, except for the first half of the first block after a reset.
// - `accepts_ok`: there is room for two results, and the stage is ready exactly
//   when there is room, except in the clock after a reset.
// - `value_ok`: a result is offered once every result before it has been
//   delivered. With a from the first half of a block, and b from the same place
//   in the second half, the results are (a + b)/2 for the first half and
//   (a - b)/2 for the second. With ROTATE, b is multiplied by -j first in every
//   second block. Results are rounded half to even and saturated. `mark` picks
//   the result to follow. The solver may raise it at any time, so this holds for
//   every result.
//
// Reset may come at any time. Nothing is promised before the first one.
`default_nettype none

module butterfly_proof #(
    parameter WIDTH      = 3,
    parameter LOG2_DEPTH = 1,
    parameter ROTATE     = 1
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             i_valid,
    input  wire [WIDTH-1:0] i_re,
    input  wire [WIDTH-1:0] i_im,
    input  wire             o_ready,
    input  wire             mark,
    output wire             offers_ok,
    output wire             accepts_ok,
    output wire             value_ok
);

    localparam DEPTH = 1 << LOG2_DEPTH;

    wire             i_ready, o_valid;
    wire [WIDTH-1:0] o_re, o_im;

    gf180fft_butterfly #(
        .WIDTH     (WIDTH),
        .LOG2_DEPTH(LOG2_DEPTH),
        .ROTATE    (ROTATE)
    ) u_butterfly (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid),
        .i_ready(i_ready),
        .i_re   (i_re),
        .i_im   (i_im),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_re   (o_re),
        .o_im   (o_im)
    );

    wire                     accept  = i_valid & i_ready;
    wire                     deliver = o_valid & o_ready;

    // The last two half blocks, with the newest sample in the lowest bits.
    reg [4*WIDTH*DEPTH-1:0]  history;
    reg [LOG2_DEPTH+1:0]     place; // of the next sample, in a pair of blocks
    reg                      later; // the first half block is complete

    // In the second half of a block, a sample meets the one half a block before
    // it. In the first half, the last block's pairs give their differences.
    wire                     second_half = place[LOG2_DEPTH];
    wire                     turn        = ROTATE != 0 && place[LOG2_DEPTH+1] == second_half;
    wire                     creates     = accept & (second_half | later);
    wire signed [WIDTH-1:0]  a_re, a_im, b_re, b_im;
    assign {a_re, a_im} = second_half ? history[2*WIDTH*(DEPTH-1) +: 2*WIDTH] : history[2*WIDTH*(2*DEPTH-1) +: 2*WIDTH];
    assign {b_re, b_im} = second_half ? {i_re, i_im} : history[2*WIDTH*(DEPTH-1) +: 2*WIDTH];

    // b, or -j*b
    wire signed [WIDTH:0]    t_re = turn ? b_im : b_re;
    wire signed [WIDTH:0]    t_im = turn ? -b_re : b_im;

    function [WIDTH-1:0] half(input signed [WIDTH+1:0] exact);
        reg signed [WIDTH+1:0] below;
        begin
            below = exact >>> 1;
            if (exact[0] && below[0]) below = below + 1;
            half = below > (1 << (WIDTH - 1)) - 1 ? {1'b0, {(WIDTH - 1){1'b1}}} : below[WIDTH-1:0];
        end
    endfunction

    reg               started = 1'b0; // a reset has happened
    reg               after_reset;    // the last clock was a reset
    reg [1:0]         held;           // results created but not delivered
    reg               following;      // the marked result is one of them
    reg [1:0]         ahead;          // results to deliver before it
    reg [2*WIDTH-1:0] want;

    always @(posedge clk) begin
        after_reset <= rst;
        if (accept) history <= {history[2*WIDTH*(2*DEPTH-1)-1:0], i_re, i_im};
        if (rst) begin
            started   <= 1'b1;
            place     <= {(LOG2_DEPTH + 2){1'b0}};
            later     <= 1'b0;
            held      <= 2'd0;
            following <= 1'b0;
        end else begin
            held <= held + {1'b0, creates} - {1'b0, deliver};
            if (accept) begin
                place <= place + 1'b1;
                later <= later | second_half;
            end
            if (following) begin
                if (deliver) ahead <= ahead - 2'd1;
                if (deliver && ahead == 2'd0) following <= 1'b0;
            end else if (creates & mark) begin
                following <= 1'b1;
                ahead     <= held - {1'b0, deliver};
                want      <= second_half ? {half(a_re + t_re), half(a_im + t_im)} : {half(a_re - t_re), half(a_im - t_im)};
            end
        end
    end

    assign offers_ok  = ~started | (o_valid == (held != 2'd0));
    assign accepts_ok = ~started | (i_ready == (held < 2'd2 && !after_reset));
    assign value_ok   = ~started | ~following | (ahead < held && (ahead != 2'd0 || {o_re, o_im} == want));

endmodule

`default_nettype wire
