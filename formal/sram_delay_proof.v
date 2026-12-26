// What `gf180fft_sram_delay` must do, written so that a solver can prove it.
//
// The solver chooses every input and the state at power-up, with no assumptions.
// It must show that the four `*_ok` outputs are never low:
//
// - `word_ok`: an accepted word is on the output, unchanged, from the moment
//   DEPTH - 1 more words have been accepted until the next one is, unless a
//   reset comes first. This is what `delay_proof.v` says about the flip-flop
//   version. It looks only at the ports. `mark` picks the word to follow.
// - `memory_ok`: the delay line never asks for a read and a write at once, never
//   uses the memory during a reset or while `en` is low, and never reads an
//   address that it hasn't written since the last reset.
// - `count_ok` and `place_ok`: where the delay line keeps count, and where the
//   word is on its way. They look inside the delay line and are only steps
//   towards the other two, because induction needs them. They are proven too,
//   never assumed.
//
// Nothing is promised about words accepted, or addresses written, before the
// first reset.
//
// The memory below takes the place of `gf180fft_sram`, so the macros and their
// wiring are not part of the proof.
`default_nettype none

// Stores one word only, at an address that the solver chooses at power-up.
// Whatever else is read is `junk`, which nothing drives, so the solver chooses
// it anew in every clock. That covers all that a real memory can do and more:
// what holds for this one, for every choice of address, holds for a real one.
// The output is junk after any clock without a read, too.
module gf180fft_sram #(
    parameter WIDTH        = 64,
    parameter ADDRESS_BITS = 6
) (
    input  wire                    clk,
    input  wire                    read,
    input  wire                    write,
    input  wire [ADDRESS_BITS-1:0] addr,
    input  wire [WIDTH-1:0]        i_data,
    output wire [WIDTH-1:0]        o_data
);

    reg  [ADDRESS_BITS-1:0] watched;
    reg  [WIDTH-1:0]        stored;
    reg                     answer;
    wire [WIDTH-1:0]        junk;

    always @(posedge clk) begin
        watched <= watched;
        if (write && addr == watched) stored <= read ? junk : i_data;
        answer <= read && !write && addr == watched;
    end

    assign o_data = answer ? stored : junk;

endmodule

module sram_delay_proof #(
    parameter WIDTH = 32,
    parameter DEPTH = 128
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    input  wire             mark,
    output wire             word_ok,
    output wire             memory_ok,
    output wire             count_ok,
    output wire             place_ok
);

    localparam INNER = DEPTH - 2 + DEPTH % 2; // without the registers on both sides
    localparam WORDS = INNER - 2;             // in the memory
    localparam BITS  = WORDS <= 128 ? 6 : WORDS <= 256 ? 7 : 8;

    wire [WIDTH-1:0] o_data;

    gf180fft_sram_delay #(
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
    (* hierconn *) wire               \u_delay.read ;
    (* hierconn *) wire               \u_delay.write ;
    (* hierconn *) wire               \u_delay.second ;
    (* hierconn *) wire [BITS-1:0]    \u_delay.pair ;
    (* hierconn *) wire               \u_delay.full ;
    (* hierconn *) wire               \u_delay.fresh ;
    (* hierconn *) wire [WIDTH-1:0]   \u_delay.in ;
    (* hierconn *) wire [WIDTH-1:0]   \u_delay.out ;
    (* hierconn *) wire [WIDTH-1:0]   \u_delay.first ;
    (* hierconn *) wire [WIDTH-1:0]   \u_delay.kept_first ;
    (* hierconn *) wire [WIDTH-1:0]   \u_delay.kept_second ;
    (* hierconn *) wire [WIDTH-1:0]   \u_delay.read_first ;
    (* hierconn *) wire [WIDTH-1:0]   \u_delay.read_second ;
    (* hierconn *) wire [BITS-1:0]    \u_delay.u_memory.watched ;
    (* hierconn *) wire [2*WIDTH-1:0] \u_delay.u_memory.stored ;

    wire [BITS-1:0] watched = \u_delay.u_memory.watched ;

    reg              started = 1'b0; // a reset has happened
    reg  [BITS+1:0]  count;          // words since the last reset, modulo WORDS
    reg              wrapped;        // `count` has started again
    reg              was_written;    // the watched address, since the last reset
    reg              following;      // `word` is in the delay line
    reg              half;           // it is the second of its pair
    reg  [BITS+2:0]  later;          // words accepted after it
    reg  [WIDTH-1:0] word;

    // The place of the word on the input in its pair and in the memory. It gets
    // there when the next word is accepted.
    wire [BITS+1:0]  next  = count == WORDS - 1 ? 0 : count + 1'b1;
    wire             due   = started && following && later == DEPTH - 1;

    always @(posedge clk) begin
        if (rst) begin
            started     <= 1'b1;
            count       <= 0;
            wrapped     <= 1'b0;
            was_written <= 1'b0;
            following   <= 1'b0;
        end else begin
            if (\u_delay.write && \u_delay.pair == watched) was_written <= 1'b1;
            if (en) begin
                count   <= next;
                wrapped <= wrapped | (next == 0);
                if (following) begin
                    later <= later + 1'b1;
                    if (due) following <= 1'b0;
                // The solver may watch any address, so this leaves no word out.
                end else if (mark && next[BITS:1] == watched) begin
                    following <= 1'b1;
                    half      <= next[0];
                    later     <= 0;
                    word      <= i_data;
                end
            end
        end
    end

    assign word_ok = ~due | (o_data == word);

    assign memory_ok =
        ~(\u_delay.read & \u_delay.write ) & (~(\u_delay.read | \u_delay.write ) | (en & ~rst))
        & (~started | ~\u_delay.read | \u_delay.pair != watched | was_written);

    assign count_ok = ~started | (
        count < WORDS && { \u_delay.pair , \u_delay.second } == count
        && \u_delay.full == wrapped
        && (~\u_delay.fresh | \u_delay.second )
        && (watched >= WORDS / 2 || was_written == (wrapped | (watched < count[BITS+1:1]))));

    // The words accepted after this one left `in`, and the count that gives.
    wire             arrives = later == 0;
    wire [BITS+2:0]  passed  = later - 1'b1;
    wire [BITS+3:0]  total   = {watched, half} + later;
    wire [BITS+3:0]  excess  =
        total >= 3 * WORDS ? 3 * WORDS : total >= 2 * WORDS ? 2 * WORDS : total >= WORDS ? WORDS : 0;

    wire             counted = count == total - excess;
    wire [WIDTH-1:0] is_at   =
        arrives                      ? \u_delay.in :
        passed == INNER              ? o_data :
        passed == INNER - 1          ? \u_delay.out :
        passed == INNER - 2 && half  ? \u_delay.kept_second :
        passed == INNER - 2          ? (\u_delay.fresh ? \u_delay.read_first  : \u_delay.kept_first ) :
        passed == INNER - 3 && half  ? (\u_delay.fresh ? \u_delay.read_second : \u_delay.kept_second ) :
        passed == 0 && !half         ? \u_delay.first :
        half                         ? \u_delay.u_memory.stored [WIDTH-1:0] :
                                       \u_delay.u_memory.stored [2*WIDTH-1:WIDTH];

    assign place_ok = ~started | ~following | (
        later < DEPTH && {watched, half} < WORDS && counted && (arrives || excess == 0 || wrapped)
        && is_at == word);

endmodule

`default_nettype wire
