// What `gf180fft_latch_delay` must do, written so that a solver can prove it.
//
// The solver chooses every input and the state at power-up, with no assumptions.
// Each of its steps is half a clock cycle, because the latches open and close in
// between. It must show that the five `*_ok` outputs are never low:
//
// - `word_ok`: an accepted word is on the output, unchanged, from the moment
//   DEPTH - 1 more words have been accepted until the next one is, unless a
//   reset comes first. This is what `delay_proof.v` says about the shift
//   register. It looks only at the ports. `mark` picks the word to follow. The
//   solver may raise it at any time, so this holds for every word.
// - `open_ok`: latches of no more than one kind are open, and only in the first
//   half of the clock cycle. The timing constraints rely on this: no latch opens
//   in the same cycle as the one that it takes its word from.
// - `stay_ok`: the latches that a word leaves from don't open in the cycle in
//   which `o_data` gets it. If they did, some simulators would give the next word.
// - `turn_ok` and `place_ok`: which latches open next, and where the word is on
//   its way. They look inside the delay line and are only steps towards
//   `word_ok`, because induction needs them. They are proven too, never assumed.
//
// Nothing is promised about words accepted before the first reset. Gates and
// latches take no time here, so the layout's timing check has to cover that.
`default_nettype none

module latch_delay_proof #(
    parameter WIDTH  = 32,
    parameter DEPTH  = 32,
    parameter LANES  = 7,
    parameter STAGES = 5
) (
    input  wire             rst,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    input  wire             mark,
    output wire             word_ok,
    output wire             open_ok,
    output wire             stay_ok,
    output wire             turn_ok,
    output wire             place_ok
);

    (* gclk *) wire half; // the solver's steps
    reg             clk = 1'b0;
    always @(posedge half) clk <= ~clk;

    wire [WIDTH-1:0] o_data;

    gf180fft_latch_delay #(
        .WIDTH(WIDTH),
        .DEPTH(DEPTH)
    ) u_delay (
        .clk   (clk),
        .rst   (rst),
        .en    (en),
        .i_data(i_data),
        .o_data(o_data)
    );

    // `hierconn` makes Yosys connect these wires to those of the same names
    // inside `u_delay`. Without a match the solver could choose their values,
    // so the proof would fail.
    (* hierconn *) wire [LANES-1:0] \u_delay.turn ;
    (* hierconn *) wire [LANES-1:0] \u_delay.open ;

    // The test writes this file, with such a wire for every latch. Latches that
    // open together are of one kind. `latches[kind]` has their words, by stage.
    wire [WIDTH*STAGES-1:0] latches [0:LANES-1];
    `include "latches.v"

    reg                   started = 1'b0; // a reset has happened
    reg                   settled = 1'b0; // and so has another clock edge
    reg [4:0]             next;           // the lane that takes the next word
    reg                   following;      // `word` is in the delay line
    reg [$clog2(DEPTH):0] later;          // words accepted after it
    reg [4:0]             kind;           // the latches that it is in
    reg [5:0]             stage;          // where it is in its lane
    reg [4:0]             since;          // words accepted after it moved there
    reg [4:0]             last_kind;      // where it was before the latest clock edge
    reg [5:0]             last_stage;
    reg                   taken;          // `o_data` took it at that edge
    reg [WIDTH-1:0]       word;
    wire                  due = started && following && later == DEPTH - 1;

    always @(posedge clk) begin
        settled    <= started;
        last_kind  <= kind;
        last_stage <= stage;
        taken      <= ~rst & en & following & (later == DEPTH - 2);
        if (rst) begin
            started   <= 1'b1;
            next      <= 0;
            following <= 1'b0;
        end else if (en) begin
            next <= next == LANES - 1 ? 0 : next + 1'b1;
            if (following) begin
                later <= later + 1'b1;
                if (due) following <= 1'b0;
                if (since == LANES - 2) begin
                    kind  <= kind == 0 ? LANES - 1 : kind - 1'b1;
                    stage <= stage + 1'b1;
                    since <= 0;
                end else begin
                    since <= since + 1'b1;
                end
            end else if (mark) begin
                following <= 1'b1;
                later     <= 0;
                kind      <= next;
                stage     <= 0;
                since     <= 0;
                word      <= i_data;
            end
        end
    end

    assign word_ok = ~due | (o_data == word);

    assign open_ok = ~settled | (\u_delay.open == 0 || (clk && (\u_delay.open & (\u_delay.open - 1'b1)) == 0));
    assign turn_ok = ~started | (next < LANES && \u_delay.turn == 1 << next);

    wire [WIDTH*STAGES-1:0] near = latches[kind], last_near = latches[last_kind];
    wire [WIDTH-1:0]        words [0:STAGES-1], last_words [0:STAGES-1];

    genvar number;
    generate
        for (number = 0; number < STAGES; number = number + 1) begin : g_word
            assign words[number]      = near[WIDTH*number +: WIDTH];
            assign last_words[number] = last_near[WIDTH*number +: WIDTH];
        end
    endgenerate

    assign stay_ok = ~started | ~taken | ~clk | (last_words[last_stage] == word);

    assign place_ok = ~started | ~following | due | (
        later < DEPTH && kind < LANES && stage < STAGES && since < LANES - 1
        && later == stage * (LANES - 1) + since
        && next == kind + since + 1'b1 - (kind + since + 1'b1 >= LANES ? LANES : 0)
        && words[stage] == word);

endmodule

`default_nettype wire
