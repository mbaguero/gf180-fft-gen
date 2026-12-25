// What `gf180fft_delay` must do as a shift register, written so that a solver can
// prove it. `latch_delay_proof.v` is for the lines made of latches.
//
// The solver chooses every input and the state at power-up, with no assumptions.
// It must show that both `*_ok` outputs are never low:
//
// - `word_ok`: an accepted word is on the output, unchanged, from the moment
//   DEPTH - 1 more words have been accepted until the next one is. So it is
//   there when the word DEPTH places after it arrives, however long that takes.
//   This looks only at the ports. `mark` picks the word to follow. The solver
//   may raise it at any time, so this holds for every word.
// - `slot_ok`: on its way there, the word moves one slot for each word accepted
//   after it. This looks inside the delay line. It is only a step towards
//   `word_ok`, because induction needs to know where the word is. It is proven
//   too, never assumed.
//
// A shift register needs no reset, and one makes no difference. Nothing is
// promised about the output before DEPTH words have been accepted.
`default_nettype none

module delay_proof #(
    parameter WIDTH = 32,
    parameter DEPTH = 4
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    input  wire             mark,
    output wire             word_ok,
    output wire             slot_ok
);

    wire [WIDTH-1:0] o_data;

    gf180fft_delay #(
        .WIDTH  (WIDTH),
        .DEPTH  (DEPTH),
        .LATCHES(0)
    ) u_delay (
        .clk   (clk),
        .rst   (rst),
        .en    (en),
        .i_data(i_data),
        .o_data(o_data)
    );

    reg                   following = 1'b0; // `word` is in the delay line
    reg [$clog2(DEPTH):0] later;            // words accepted after it
    reg [WIDTH-1:0]       word;
    wire                  due = following && later == DEPTH - 1;

    always @(posedge clk) if (en) begin
        if (following) begin
            later <= later + 1'b1;
            if (due) following <= 1'b0;
        end else if (mark) begin
            following <= 1'b1;
            later     <= 0;
            word      <= i_data;
        end
    end

    assign word_ok = ~due | (o_data == word);

    // `hierconn` makes Yosys connect this wire to the register of that name
    // inside `u_delay`. Without a match the solver could choose its value, so
    // the proof would fail.
    (* hierconn *) wire [WIDTH*DEPTH-1:0] \u_delay.g_registers.shift ;
    wire [WIDTH-1:0] slots [0:DEPTH-1];

    genvar slot;
    generate
        for (slot = 0; slot < DEPTH; slot = slot + 1) begin : g_slot
            assign slots[slot] = \u_delay.g_registers.shift [WIDTH*slot +: WIDTH];
        end
    endgenerate

    // `later` has a bit to spare, so that it can't wrap round unnoticed.
    // verilator lint_off WIDTHTRUNC
    assign slot_ok = ~following | (later < DEPTH && slots[later] == word);
    // verilator lint_on WIDTHTRUNC

endmodule

`default_nettype wire
