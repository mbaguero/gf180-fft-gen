// Output register with a ready/valid handshake on both sides.
//
// A transfer happens on a clock edge where valid and ready are both high.
// `i_ready` comes straight from a register, so a stall never has to cross more
// than one stage in a clock. The sender may therefore deliver one more sample
// after the receiver stops, and the spare register holds it. Data moves on
// every clock while the receiver is ready.
`default_nettype none

module gf180fft_slice #(
    parameter WIDTH = 32
) (
    input  wire             clk,
    input  wire             rst,
    input  wire             i_valid,
    output reg              i_ready,
    input  wire [WIDTH-1:0] i_data,
    output reg              o_valid,
    input  wire             o_ready,
    output reg  [WIDTH-1:0] o_data
);

    reg              full;
    reg  [WIDTH-1:0] spare;
    wire             take = i_valid & i_ready;
    wire             step = ~o_valid | o_ready;
    wire             next_full = ~step & (full | take);

    // `i_ready` stays low during reset, so nothing can be lost there.
    always @(posedge clk) begin
        if (rst) begin
            i_ready <= 1'b0;
            full    <= 1'b0;
            o_valid <= 1'b0;
        end else begin
            i_ready <= ~next_full;
            full    <= next_full;
            if (step) o_valid <= full | take;
        end
    end

    // Each register loads only when it gets a new sample, so that its clock can
    // stop otherwise.
    always @(posedge clk) begin
        if (take & ~step) spare <= i_data;
        if (step & (full | take)) o_data <= full ? spare : i_data;
    end

endmodule

`default_nettype wire
