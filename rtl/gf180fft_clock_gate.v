// Clock gate. `o_clk` is `clk` in the cycles that start with `i_en` high, and
// low in all others.
`default_nettype none

module gf180fft_clock_gate (
    input  wire clk,
    input  wire i_en,
    output wire o_clk
);

    // `i_en` may still change while `clk` is low. Once `clk` rises, `open` holds.
    reg open;
    /* verilator lint_off LATCH */
    always @* if (~clk) open = i_en;
    /* verilator lint_on LATCH */

    assign o_clk = clk & open;

endmodule

`default_nettype wire
