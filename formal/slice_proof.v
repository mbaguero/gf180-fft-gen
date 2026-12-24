// What `gf180fft_slice` must do, written so that a solver can prove it.
//
// The solver chooses every input and the state at power-up, with no assumptions.
// It must show that the three `*_ok` outputs are never low. They look only at
// the register's ports. Together they say that the words delivered are exactly
// the words accepted, in the same order:
//
// - `offers_ok`: a word is offered exactly when one is held. The register never
//   invents or repeats a word, and never sits on one.
// - `accepts_ok`: there is room for two words, and the register is ready
//   exactly when there is room, except in the clock after a reset.
// - `word_ok`: an accepted word is offered, unchanged, once every word accepted
//   before it has been delivered. `mark` picks the word to follow. The solver
//   may raise it at any time, so this holds for every word.
//
// Reset may come at any time. It drops the words held, and one arriving in the
// same clock. Nothing is promised before the first reset.
`default_nettype none

module slice_proof #(
    parameter WIDTH = 32
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             i_valid,
    input  wire [WIDTH-1:0] i_data,
    input  wire             o_ready,
    input  wire             mark,
    output wire             offers_ok,
    output wire             accepts_ok,
    output wire             word_ok
);

    wire             i_ready, o_valid;
    wire [WIDTH-1:0] o_data;

    gf180fft_slice #(
        .WIDTH(WIDTH)
    ) u_slice (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid),
        .i_ready(i_ready),
        .i_data (i_data),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_data (o_data)
    );

    wire             accept  = i_valid & i_ready;
    wire             deliver = o_valid & o_ready;

    reg              started = 1'b0; // a reset has happened
    reg              after_reset;    // the last clock was a reset
    reg  [1:0]       held;           // words accepted but not delivered
    reg              following;      // `word` is one of them
    reg  [1:0]       ahead;          // words to deliver before it
    reg  [WIDTH-1:0] word;

    always @(posedge clk) begin
        after_reset <= rst;
        if (rst) begin
            started   <= 1'b1;
            held      <= 2'd0;
            following <= 1'b0;
        end else begin
            held <= held + {1'b0, accept} - {1'b0, deliver};
            if (following) begin
                if (deliver) ahead <= ahead - 2'd1;
                if (deliver && ahead == 2'd0) following <= 1'b0;
            end else if (accept & mark) begin
                following <= 1'b1;
                ahead     <= held - {1'b0, deliver};
                word      <= i_data;
            end
        end
    end

    assign offers_ok  = ~started | (o_valid == (held != 2'd0));
    assign accepts_ok = ~started | (i_ready == (held < 2'd2 && !after_reset));
    assign word_ok    = ~started | ~following | (ahead < held && (ahead != 2'd0 || o_data == word));

endmodule

`default_nettype wire
