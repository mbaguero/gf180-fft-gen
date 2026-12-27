// Delay line made of latches. It moves only when `en` is high.
//
// A flip-flop holds two latches, so a shift register needs two for every bit.
// Here, LANES - 1 words share one spare word of latches instead. The words are
// dealt out to the lanes in turn, and move along their lane in stages. With
// each word that comes in, the latches of one kind open: one stage in every
// lane, whose own word has already moved on.
//
// Latches open only in the first half of a clock cycle, and those that they take
// their words from open in a later cycle. So no word can slip through two stages,
// and nothing has to hold it back. A shift register needs a buffer for that
// behind nearly every flip-flop.
//
// `o_data` is the word that came in DEPTH - 1 words before the latest one.
`default_nettype none

module gf180fft_latch_delay #(
    parameter WIDTH = 32,
    parameter DEPTH = 32
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    output reg  [WIDTH-1:0] o_data
);

    // The number of lanes that takes the least area. Besides its latches, a lane
    // costs about half a word: for its clock gate, and to pick the word to leave.
    function integer cheapest(input integer depth);
        integer lanes, halves, least;
        begin
            cheapest = 2;
            least = 0;
            for (lanes = 2; lanes <= 20; lanes = lanes + 1) begin
                halves = lanes * (2 * ((depth + lanes - 3) / (lanes - 1)) + 1);
                if (lanes == 2 || halves < least) begin
                    least = halves;
                    cheapest = lanes;
                end
            end
        end
    endfunction

    // A word stays in each stage while LANES - 1 more come in. It leaves for
    // `o_data` early enough that its latches don't open at the same time.
    localparam LANES  = cheapest(DEPTH);
    localparam STAGES = (DEPTH + LANES - 3) / (LANES - 1);

    reg  [LANES-1:0] turn; // one bit is high, for the lane that takes the next word
    wire [LANES-1:0] open;

    always @(posedge clk) begin
        if (rst)     turn <= {{(LANES - 1){1'b0}}, 1'b1};
        else if (en) turn <= {turn[LANES-2:0], turn[LANES-1]};
    end

    // The latest word goes to every lane. In a long line, the lanes lie so far
    // apart that one register would need many buffers to reach them all. So
    // neighboring lanes share a copy of it. Each copy has an enable of its own,
    // and with it a clock gate, or synthesis would merge them again.
    localparam COPIES = DEPTH > 256 ? 4 : 1;
    wire [WIDTH*COPIES-1:0] first;

    genvar copy, lane, stage;
    generate
        for (copy = 0; copy < COPIES; copy = copy + 1) begin : g_copy
            wire             copy_en;
            reg  [WIDTH-1:0] latest;
            if (COPIES == 1) begin : g_only
                assign copy_en = en;
            end else begin : g_part
                gf180fft_enable u_enable (.i_en(en), .o_en(copy_en));
            end
            always @(posedge clk) if (copy_en) latest <= i_data;
            assign first[WIDTH*copy +: WIDTH] = latest;
        end

        for (lane = 0; lane < LANES; lane = lane + 1) begin : g_lane
            gf180fft_clock_gate u_gate (
                .clk  (clk),
                .i_en (en & turn[lane]),
                .o_clk(open[lane])
            );

            for (stage = 0; stage < STAGES; stage = stage + 1) begin : g_stage
                wire [WIDTH-1:0] source;
                reg  [WIDTH-1:0] word;
                if (stage == 0) begin : g_first
                    assign source = first[WIDTH*(lane*COPIES/LANES) +: WIDTH];
                end else begin : g_later
                    assign source = g_stage[stage-1].word;
                end
                /* verilator lint_off LATCH */
                always @* if (open[(lane + STAGES * LANES - stage) % LANES]) word = source;
                /* verilator lint_on LATCH */
            end

            // The word to leave next came in DEPTH - 1 turns ago. `leaving` is
            // that word if it is in this lane or an earlier one, or else 0.
            wire             last = turn[(lane + DEPTH - 1) % LANES];
            wire [WIDTH-1:0] own  = g_stage[STAGES-1].word & {WIDTH{last}};
            wire [WIDTH-1:0] leaving;
            if (lane == 0) begin : g_first
                assign leaving = own;
            end else begin : g_later
                assign leaving = own | g_lane[lane-1].leaving;
            end
        end
    endgenerate

    always @(posedge clk) if (en) o_data <= g_lane[LANES-1].leaving;

endmodule

`default_nettype wire
