// What `gf180fft_reorder` must do, written so that a solver can prove it.
//
// The solver chooses every input and the state at power-up. It must show that
// all `*_ok` outputs are never low. The first three look only at the ports:
//
// - `offers_ok`: a result is offered exactly when one is due. The first is due
//   once DELAY + 1 samples are in, and each further sample makes one more due. So
//   no result is invented, repeated or late.
// - `accepts_ok`: a sample can go in, except right after a reset and while two
//   results wait for the receiver.
// - `result_ok`: a sample comes out unchanged, and in its right place: the
//   position in its frame, with the bits in reverse, says how many results of the
//   frame come before it. `mark` picks the sample to follow. The solver may raise
//   it at any time, so this holds for every sample.
//
// - `inside_ok` looks inside. It says where the sample is on its way through the
//   delay lines. It is only a step towards `result_ok`, because induction needs
//   to know that. It is proven too, never assumed.
//
// Nothing is promised before the first reset.
`default_nettype none

module reorder_proof #(
    parameter WIDTH       = 1,
    parameter LOG2_POINTS = 4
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
    output wire             result_ok,
    output wire             inside_ok
);

    // Counters have bits to spare, so that they can't wrap round unnoticed.
    localparam BITS  = LOG2_POINTS + 2;
    localparam SWAPS = LOG2_POINTS / 2;
    localparam [BITS-1:0] DELAY = ((1 << (LOG2_POINTS - SWAPS)) - 1) * ((1 << SWAPS) - 1);

    wire             i_ready, o_valid;
    wire [WIDTH-1:0] o_re, o_im;

    gf180fft_reorder #(
        .WIDTH      (WIDTH),
        .LOG2_POINTS(LOG2_POINTS)
    ) u_reorder (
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

    reg                    started = 1'b0; // a reset has happened
    reg                    after_reset;    // the last clock was a reset
    reg  [BITS-1:0]        filled;         // samples since the reset, up to DELAY
    reg  [LOG2_POINTS-1:0] place;          // place in its frame of the next sample
    reg  [1:0]             waiting;        // results that are due but not delivered
    reg                    following;      // the marked sample is inside
    reg  [2*WIDTH-1:0]     word;           // its value
    reg  [LOG2_POINTS-1:0] position;       // its place in its frame
    reg  [BITS-1:0]        later;          // samples accepted after it, up to `path`
    reg  [BITS-1:0]        ahead;          // results to deliver before it

    wire            full    = filled == DELAY;
    wire            accept  = i_valid & i_ready;
    wire            due     = accept & full;
    wire            deliver = o_valid & o_ready;

    // The way of the marked sample. It passes the delay line of each swap up to
    // twice, and moves one slot for each sample accepted after it. Then it waits
    // in the register at the output.
    wire [BITS-1:0]  entered [0:SWAPS]; // `later` when it gets to each swap
    wire [SWAPS-1:0] slot_ok;
    wire [BITS-1:0]  path = entered[SWAPS];

    assign entered[0] = {BITS{1'b0}};

    function [BITS-1:0] reversed(input [LOG2_POINTS-1:0] index);
        integer i;
        begin
            reversed = {BITS{1'b0}};
            for (i = 0; i < LOG2_POINTS; i = i + 1) reversed[LOG2_POINTS-1-i] = index[i];
        end
    endfunction

    // Results before the next sample that are not due yet. Before the delay lines
    // are full, no result of the first frame is.
    wire [BITS-1:0] earlier = reversed(place) + (full ? DELAY - {2'b00, place} : {BITS{1'b0}});

    always @(posedge clk) begin
        after_reset <= rst;
        if (rst) begin
            started   <= 1'b1;
            filled    <= {BITS{1'b0}};
            place     <= {LOG2_POINTS{1'b0}};
            waiting   <= 2'd0;
            following <= 1'b0;
        end else begin
            waiting <= waiting + {1'b0, due} - {1'b0, deliver};
            if (accept) begin
                place <= place + 1'b1;
                if (~full) filled <= filled + 1'b1;
            end
            if (following) begin
                if (accept && later != path) later <= later + 1'b1;
                if (deliver) ahead <= ahead - 1'b1;
                if (deliver && ahead == 0) following <= 1'b0;
            end else if (accept & mark) begin
                following <= 1'b1;
                word      <= {i_re, i_im};
                position  <= place;
                later     <= {BITS{1'b0}};
                ahead     <= earlier + {{(BITS - 2){1'b0}}, waiting} - {{(BITS - 1){1'b0}}, deliver};
            end
        end
    end

    assign offers_ok  = ~started | (o_valid == (waiting != 2'd0));
    assign accepts_ok = ~started | (i_ready == (waiting < 2'd2 && !after_reset));
    assign result_ok  = ~started | ~following | ~o_valid | (ahead != 0) | ({o_re, o_im} == word);

    // `hierconn` makes Yosys connect these wires to the registers of that name
    // inside `u_reorder`. Without a match the solver could choose their values, so
    // the proof would fail.
    (* hierconn *) wire [LOG2_POINTS-1:0] \u_reorder.count ;
    (* hierconn *) wire                   \u_reorder.primed ;
    (* hierconn *) wire [2*WIDTH-1:0]     \u_reorder.u_output.spare ;
    (* hierconn *) wire                   \u_reorder.u_output.full ;

    genvar swap;
    generate
        for (swap = 0; swap < SWAPS; swap = swap + 1) begin : \u_reorder.g_swap
            localparam LOW   = swap;
            localparam HIGH  = LOG2_POINTS - 1 - swap;
            localparam [BITS-1:0] DEPTH = (1 << HIGH) - (1 << LOW);

            (* hierconn *) wire [2*WIDTH*DEPTH-1:0] \u_delay.shift ;
            (* hierconn *) wire [DEPTH-1:0]         \u_delay.fresh ;

            wire            once  = position[HIGH] == position[LOW];
            wire            never = position[HIGH] & ~position[LOW];
            wire [BITS-1:0] stay  = never ? {BITS{1'b0}} : once ? DEPTH : DEPTH << 1;
            wire [BITS-1:0] since = later - entered[swap];
            wire [BITS-1:0] slot  = since < DEPTH ? since : since - DEPTH;

            assign entered[swap+1] = entered[swap] + stay;
            assign slot_ok[swap]   = later < entered[swap] || later >= entered[swap+1] ||
                                     (\u_delay.fresh [slot] && \u_delay.shift [2*WIDTH*slot +: 2*WIDTH] == word);
        end
    endgenerate

    // The counters inside agree with the ones above.
    wire counts  = \u_reorder.count == place && \u_reorder.primed == full && \u_reorder.u_output.full == (waiting == 2'd2) &&
                   waiting != 2'd3 && filled <= DELAY && (full || (filled == {2'b00, place} && waiting == 2'd0));
    // The sample is in a delay line, and its way ends when the last result before it is due.
    wire moving  = later != path;
    wire in_line = &slot_ok && later < path && place == position + 1'b1 + later[LOG2_POINTS-1:0] &&
                   (full ? ahead + later + 1'b1 == path + {{(BITS - 2){1'b0}}, waiting}
                         : ahead == reversed(position) && filled == {2'b00, position} + 1'b1 + later);
    // The sample is on the output, or waits behind the result that is.
    wire at_end  = ahead < {{(BITS - 2){1'b0}}, waiting} && (ahead == 0 || \u_reorder.u_output.spare == word);

    assign inside_ok = ~started | (counts && (~following || (moving ? in_line : at_end)));

endmodule

`default_nettype wire
