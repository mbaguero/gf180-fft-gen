// Example: a 64-point FFT that flushes itself.
//
// An FFT holds back the last results of a frame until the next frame arrives.
// When the sender pauses after a whole frame, this module pushes them out with
// zeros. That leaves the FFT partway into a frame of zeros, so it then resets
// the FFT, and the next sample starts a new frame.
//
// A flush starts after a pause of 2**LOG2_PAUSE clocks, and the sender has to
// wait until it is over. So make the pause longer than the gaps between the
// samples of a slow sender. A pause inside a frame never starts a flush.
//
// The ports are those of the FFT, except for rst_n and o_bin. To wrap another
// FFT, change `fft64`, WIDTH and LOG2_POINTS. docs/integration.md explains the
// rules that this module follows.
`default_nettype none

module fft_autoflush #(
    parameter WIDTH       = 16,
    parameter LOG2_POINTS = 6,
    parameter LOG2_PAUSE  = 6
) (
    input  wire                   clk,
    input  wire                   rst_n, // may come from a pin, low for at least two clocks
    input  wire                   i_valid,
    output wire                   i_ready,
    input  wire [WIDTH-1:0]       i_re,
    input  wire [WIDTH-1:0]       i_im,
    output wire                   o_valid,
    input  wire                   o_ready,
    output wire                   o_first,
    output wire [LOG2_POINTS-1:0] o_bin, // the frequency of this result
    output wire [WIDTH-1:0]       o_re,
    output wire [WIDTH-1:0]       o_im
);

    // The FFT's reset must change in step with the clock. A pin doesn't, so it
    // passes two registers first.
    reg [1:0] running;
    always @(posedge clk) running <= {running[0], rst_n};
    wire rst = ~running[1];

    // Samples taken and results given, modulo four frames. The FFT holds less
    // than three, so these are equal only when every result has left.
    reg  [LOG2_POINTS+1:0] taken, given;
    wire                   empty = taken == given;

    reg                    flushing;
    reg  [LOG2_PAUSE-1:0]  pause;
    wire                   paused  = ~i_valid & ~empty & ~(|taken[LOG2_POINTS-1:0]);
    wire                   flushed = flushing & empty;

    wire fft_ready, fft_valid, fft_first;

    fft64 u_fft (
        .clk    (clk),
        .rst    (rst | flushed),
        .i_valid(i_valid | flushing), // never waits for `fft_ready`
        .i_ready(fft_ready),
        .i_re   (flushing ? {WIDTH{1'b0}} : i_re),
        .i_im   (flushing ? {WIDTH{1'b0}} : i_im),
        .o_valid(fft_valid),
        .o_ready(o_ready),
        .o_first(fft_first),
        .o_re   (o_re),
        .o_im   (o_im)
    );

    // `fft_ready` is also high during reset, when the FFT takes nothing.
    assign i_ready = fft_ready & ~flushing & ~rst;
    // Once every result has left, what comes out belongs to the zeros.
    assign o_valid = fft_valid & ~empty;
    assign o_first = fft_first & ~empty;

    always @(posedge clk) begin
        pause <= paused ? pause + 1'b1 : {LOG2_PAUSE{1'b0}};
        if (rst | flushed) begin
            flushing <= 1'b0;
            taken    <= {LOG2_POINTS+2{1'b0}};
            given    <= {LOG2_POINTS+2{1'b0}};
        end else begin
            if (paused & (&pause)) flushing <= 1'b1;
            // Only valid and ready together move a sample or a result.
            if (i_valid & i_ready) taken <= taken + 1'b1;
            if (o_valid & o_ready) given <= given + 1'b1;
        end
    end

    // Results come in bit-reversed order. In natural order, o_bin would be the
    // same bits of `given` as they are.
    genvar k;
    generate
        for (k = 0; k < LOG2_POINTS; k = k + 1) begin : g_bin
            assign o_bin[k] = given[LOG2_POINTS-1-k];
        end
    endgenerate

endmodule

`default_nettype wire
