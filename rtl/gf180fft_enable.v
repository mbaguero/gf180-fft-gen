// Copy of an enable, for one part of a large group of registers.
//
// The layout settings keep this module apart during synthesis, so each copy
// gets a clock gate of its own. Without it, all registers with the same enable
// would share one gate.
`default_nettype none

module gf180fft_enable (
    input  wire i_en,
    output wire o_en
);

    assign o_en = i_en;

endmodule

`default_nettype wire
