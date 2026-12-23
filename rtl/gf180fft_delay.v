// Shift register that moves only when `en` is high.
`default_nettype none

module gf180fft_delay #(
    parameter WIDTH = 32,
    parameter DEPTH = 32
) (
    input  wire             clk,
    input  wire             en,
    input  wire [WIDTH-1:0] i_data,
    output wire [WIDTH-1:0] o_data
);

    reg [WIDTH*DEPTH-1:0] shift;

    generate
        if (DEPTH == 1) begin : g_single
            always @(posedge clk) if (en) shift <= i_data;
        end else begin : g_many
            always @(posedge clk) if (en) shift <= {shift[WIDTH*(DEPTH-1)-1:0], i_data};
        end
    endgenerate

    assign o_data = shift[WIDTH*DEPTH-1 -: WIDTH];

endmodule

`default_nettype wire
