// Stands in for the delay line in the proofs of the stages around it.
//
// Once DEPTH words have come in since the last reset, `o_data` is the word that
// came in DEPTH words ago. Until then, the solver chooses it anew in every clock.
// That is all the proofs of the real delay lines promise, whether they are made
// of flip-flops, latches or SRAM. So a stage that is right with this one is right
// with each of them.
`default_nettype none

module gf180fft_delay #(
    parameter WIDTH   = 32,
    parameter DEPTH   = 32,
    parameter LATCHES = 1
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    output wire [WIDTH-1:0] o_data
);

    reg  [WIDTH*DEPTH-1:0] shift;
    reg  [DEPTH-1:0]       fresh; // which words came in since the last reset
    wire [WIDTH-1:0]       any;   // the solver's choice, because nothing drives it

    always @(posedge clk) begin
        if (rst)     fresh <= {DEPTH{1'b0}};
        else if (en) fresh <= {fresh, 1'b1};
    end

    always @(posedge clk) if (en) shift <= {shift, i_data};

    assign o_data = fresh[DEPTH-1] ? shift[WIDTH*DEPTH-1 -: WIDTH] : any;

endmodule

`default_nettype wire
