// Example: the core of a chip with a 64-point FFT.
//
// It takes the place of chip_core in the wafer.space project template, which
// adds the pads. ../README.md lists the pins and shows how to build the chip.
//
// A quarter-size slot has 42 signal pins, and the FFT needs 69 without its clock
// and reset. So each part of a number crosses the pins in a transfer of its own:
// first the real part, then the imaginary part. That halves the speed.
//
// With `test` high, the chip tests its FFT at full speed instead. It makes its
// own samples, and the pins only give a signature of the results.
`default_nettype none

module chip_core #(
    parameter NUM_INPUT_PADS  = 4,
    parameter NUM_BIDIR_PADS  = 38, // 38 or more
    parameter NUM_ANALOG_PADS = 4
) (
`ifdef USE_POWER_PINS
    inout  wire VDD,
    inout  wire VSS,
`endif
    input  wire clk,
    input  wire rst_n, // low for at least three clocks

    input  wire [NUM_INPUT_PADS-1:0] input_in,
    output wire [NUM_INPUT_PADS-1:0] input_pu, // pull up
    output wire [NUM_INPUT_PADS-1:0] input_pd, // pull down

    input  wire [NUM_BIDIR_PADS-1:0] bidir_in,
    output wire [NUM_BIDIR_PADS-1:0] bidir_out,
    output wire [NUM_BIDIR_PADS-1:0] bidir_oe, // drive the pin
    output wire [NUM_BIDIR_PADS-1:0] bidir_cs, // Schmitt trigger
    output wire [NUM_BIDIR_PADS-1:0] bidir_sl, // slow edges
    output wire [NUM_BIDIR_PADS-1:0] bidir_ie, // read the pin
    output wire [NUM_BIDIR_PADS-1:0] bidir_pu, // pull up
    output wire [NUM_BIDIR_PADS-1:0] bidir_pd, // pull down

    inout  wire [NUM_ANALOG_PADS-1:0] analog
);

    localparam WIDTH = 16;
    localparam SPARE = NUM_BIDIR_PADS - 37;

    // The pins. The inputs may change as soon as the clock rises, but the clock
    // takes some time to get from its pin to the registers. So these registers
    // take the inputs when the clock falls, far away from any change.
    reg              test, o_ready, i_valid;
    reg  [WIDTH-1:0] i_data;
    always @(negedge clk) {test, o_ready, i_valid, i_data} <= {input_in[0], bidir_in[35], bidir_in[16:0]};

    wire             i_ready, o_valid, o_first;
    wire [WIDTH-1:0] o_data;

    assign bidir_out = {{SPARE{1'b0}}, o_first, 1'b0, o_valid, o_data, i_ready, 17'b0};
    assign bidir_oe  = {{SPARE{1'b0}}, 1'b1, 1'b0, 1'b1, {WIDTH{1'b1}}, 1'b1, 17'b0};
    assign bidir_ie  = ~bidir_oe;
    assign bidir_cs  = {NUM_BIDIR_PADS{1'b0}};
    assign bidir_sl  = {NUM_BIDIR_PADS{1'b0}};

    // An input that nothing is connected to reads as 0, except for `o_ready`.
    assign bidir_pu  = {{SPARE{1'b0}}, 2'b01, 35'b0};
    assign bidir_pd  = bidir_ie & ~bidir_pu;
    assign input_pu  = {NUM_INPUT_PADS{1'b0}};
    assign input_pd  = {NUM_INPUT_PADS{1'b1}};

    // The FFT's reset must change in step with the clock. A pin doesn't, so it
    // passes two registers first.
    reg [1:0] running;
    always @(posedge clk) running <= {running[0], rst_n};
    wire rst = ~running[1];

    // The mode can change only during reset.
    reg testing;
    always @(posedge clk) if (rst) testing <= test;

    wire             pins_valid, fft_ready, fft_valid, fft_first, pins_ready;
    wire [WIDTH-1:0] pins_re, pins_im, fft_re, fft_im;
    wire             test_ready, test_done;
    wire [WIDTH-1:0] test_re, test_im;
    wire [31:0]      signature;

    // The two halves that the mode doesn't use stay in reset.
    chip_input #(.WIDTH(WIDTH)) u_input (
        .clk    (clk),
        .rst    (rst | testing),
        .i_valid(i_valid),
        .i_ready(i_ready),
        .i_data (i_data),
        .o_valid(pins_valid),
        .o_ready(fft_ready),
        .o_re   (pins_re),
        .o_im   (pins_im)
    );

    fft64 u_fft (
        .clk    (clk),
        .rst    (rst),
        .i_valid(testing | pins_valid),
        .i_ready(fft_ready),
        .i_re   (testing ? test_re : pins_re),
        .i_im   (testing ? test_im : pins_im),
        .o_valid(fft_valid),
        .o_ready(testing ? test_ready : pins_ready),
        .o_first(fft_first),
        .o_re   (fft_re),
        .o_im   (fft_im)
    );

    chip_self_test u_test (
        .clk        (clk),
        .rst        (rst | ~testing),
        .o_ready    (fft_ready),
        .o_re       (test_re),
        .o_im       (test_im),
        .i_valid    (fft_valid),
        .i_ready    (test_ready),
        .i_first    (fft_first),
        .i_re       (fft_re),
        .i_im       (fft_im),
        .o_done     (test_done),
        .o_signature(signature)
    );

    // In a test, the signature crosses the pins like a result, again and again.
    chip_output #(.WIDTH(WIDTH)) u_output (
        .clk    (clk),
        .rst    (rst),
        .i_valid(testing ? test_done : fft_valid),
        .i_ready(pins_ready),
        .i_first(testing | fft_first),
        .i_re   (testing ? signature[31:16] : fft_re),
        .i_im   (testing ? signature[15:0] : fft_im),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_first(o_first),
        .o_data (o_data)
    );

    wire unused = &{1'b0, input_in, bidir_in, analog};

endmodule

`default_nettype wire
