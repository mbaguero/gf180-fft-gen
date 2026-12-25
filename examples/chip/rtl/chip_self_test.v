// Makes pseudorandom samples for an FFT, and condenses its results into a
// signature. One wrong bit in any result changes the signature.
//
// Samples and signature are 32-bit shift registers with feedback from
// x^32 + x^22 + x^2 + x + 1. The first one runs through all of its 2^32 - 1
// states. In the second half of the test, the receiver of the results pauses in
// about one clock of four. That tests the handshakes between the FFT's stages,
// and it doesn't change the signature.
`default_nettype none

module chip_self_test #(
    parameter LOG2_RESULTS = 14 // 256 frames of 64 points
) (
    input  wire        clk,
    input  wire        rst,

    // Samples. There is always one.
    input  wire        o_ready,
    output wire [15:0] o_re,
    output wire [15:0] o_im,

    // Results.
    input  wire        i_valid,
    output wire        i_ready,
    input  wire        i_first,
    input  wire [15:0] i_re,
    input  wire [15:0] i_im,

    output wire        o_done,
    output reg  [31:0] o_signature
);

    reg [31:0] noise;
    assign {o_re, o_im} = noise;

    always @(posedge clk) begin
        if (rst) noise <= 32'hFFFFFFFF;
        else if (o_ready) noise <= {noise[30:0], noise[31] ^ noise[21] ^ noise[1] ^ noise[0]};
    end

    reg [LOG2_RESULTS:0] count;
    assign o_done = count[LOG2_RESULTS];

    // This one runs through 31 states, and two bits are 0 in seven of them.
    reg [4:0] beat;
    assign i_ready = ~count[LOG2_RESULTS-1] | (|beat[1:0]);

    always @(posedge clk) begin
        if (rst) beat <= 5'b11111;
        else beat <= {beat[3:0], beat[4] ^ beat[2]};
    end

    wire feedback = o_signature[31] ^ o_signature[21] ^ o_signature[1] ^ o_signature[0];

    always @(posedge clk) begin
        if (rst) begin
            count       <= {LOG2_RESULTS+1{1'b0}};
            o_signature <= 32'b0;
        end else if (i_valid & i_ready & ~o_done) begin
            count       <= count + 1'b1;
            o_signature <= {o_signature[30:0], feedback ^ i_first} ^ {i_re, i_im};
        end
    end

endmodule

`default_nettype wire
