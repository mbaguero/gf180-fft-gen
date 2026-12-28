// What `gf180fft_rotator` must do, written so that a solver can prove it.
//
// The solver chooses every input and the state at power-up. It must show that
// the three `*_ok` outputs are never low. They look only at the rotator's ports:
//
// - `offers_ok`: a result is offered only while a sample is inside. The rotator
//   never invents or repeats one.
// - `arrives_ok`: a sample is on the output once the receiver has been ready for
//   five clocks after the sample went in. So no sample gets lost, or stuck
//   behind a gap.
// - `value_ok`: a result is the exact product of its sample and that sample's
//   factor, rounded half to even and saturated. Results come out in the order of
//   the samples. `mark` picks the sample to follow. The solver may raise it at
//   any time, so this holds for every sample.
//
// Nothing is promised before the first reset, nor for a factor that is much
// longer than 1.
`default_nettype none

module rotator_proof #(
    parameter WIDTH         = 3,
    parameter TWIDDLE_WIDTH = 4,
    parameter FAST          = 0
) (
    input  wire                     clk,
    input  wire                     rst,
    input  wire                     i_valid,
    input  wire [WIDTH-1:0]         i_re,
    input  wire [WIDTH-1:0]         i_im,
    input  wire [TWIDDLE_WIDTH-1:0] i_w_re,
    input  wire [TWIDDLE_WIDTH-1:0] i_w_im,
    input  wire                     o_ready,
    input  wire                     mark,
    output wire                     offers_ok,
    output wire                     arrives_ok,
    output wire                     value_ok
);

    localparam FRACTION = TWIDDLE_WIDTH - 2;
    localparam EXACT    = WIDTH + TWIDDLE_WIDTH + 1;

    wire             i_ready, o_valid;
    wire [WIDTH-1:0] o_re, o_im;

    gf180fft_rotator #(
        .WIDTH        (WIDTH),
        .TWIDDLE_WIDTH(TWIDDLE_WIDTH),
        .FAST         (FAST)
    ) u_rotator (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid),
        .i_ready(i_ready),
        .i_re   (i_re),
        .i_im   (i_im),
        .i_w_re (i_w_re),
        .i_w_im (i_w_im),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_re   (o_re),
        .o_im   (o_im)
    );

    // The exact products, and the definition of rounding: take the integer below,
    // and add one if the rest is over a half, or is a half and the integer is odd.
    wire signed [EXACT-1:0] exact_re = $signed(i_re) * $signed(i_w_re) - $signed(i_im) * $signed(i_w_im);
    wire signed [EXACT-1:0] exact_im = $signed(i_re) * $signed(i_w_im) + $signed(i_im) * $signed(i_w_re);

    function [WIDTH-1:0] result(input signed [EXACT-1:0] exact);
        reg signed [EXACT-1:0] below;
        reg [FRACTION-1:0]     rest;
        begin
            below = exact >>> FRACTION;
            rest  = exact[FRACTION-1:0];
            if (rest > (1 << (FRACTION - 1)) || (rest == (1 << (FRACTION - 1)) && below[0])) below = below + 1;
            if (below > (1 << (WIDTH - 1)) - 1)   result = {1'b0, {(WIDTH - 1){1'b1}}};
            else if (below < -(1 << (WIDTH - 1))) result = {1'b1, {(WIDTH - 1){1'b0}}};
            else                                  result = below[WIDTH-1:0];
        end
    endfunction

    // The rotator needs a factor whose parts add up to less than 2, whatever their
    // signs. They do for every factor of length 1.
    localparam signed [TWIDDLE_WIDTH:0] TWO = 1 << (TWIDDLE_WIDTH - 1);
    wire signed [TWIDDLE_WIDTH:0] w_sum  = $signed(i_w_im) + $signed(i_w_re);
    wire signed [TWIDDLE_WIDTH:0] w_diff = $signed(i_w_im) - $signed(i_w_re);
    wire fits = w_sum < TWO && w_sum > -TWO && w_diff < TWO && w_diff > -TWO;

    wire             accept  = i_valid & i_ready;
    wire             deliver = o_valid & o_ready;

    reg              started = 1'b0; // a reset has happened
    reg  [3:0]       held;           // samples accepted but not delivered
    reg              following;      // the marked sample is one of them
    reg  [3:0]       ahead;          // samples to deliver before it
    reg  [2:0]       moves;          // clocks since it went in with a ready receiver
    reg  [WIDTH-1:0] want_re, want_im;

    always @(posedge clk) begin
        if (rst) begin
            started   <= 1'b1;
            held      <= 4'd0;
            following <= 1'b0;
        end else begin
            held <= held + {3'd0, accept} - {3'd0, deliver};
            if (following) begin
                if (deliver) ahead <= ahead - 4'd1;
                if (deliver && ahead == 4'd0) following <= 1'b0;
                if (o_ready) moves <= moves + 3'd1;
            end else if (accept & mark & fits) begin
                following <= 1'b1;
                ahead     <= held - {3'd0, deliver};
                moves     <= 3'd0;
                want_re   <= result(exact_re);
                want_im   <= result(exact_im);
            end
        end
    end

    assign offers_ok  = ~started | ~o_valid | (held != 4'd0);
    assign arrives_ok = ~started | ~following | (moves < 3'd5) | (o_valid && ahead == 4'd0);
    assign value_ok   = ~started | ~following | ~o_valid | (ahead != 4'd0) | (o_re == want_re && o_im == want_im);

endmodule

`default_nettype wire
