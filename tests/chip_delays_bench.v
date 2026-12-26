// The example chip with the delays of its finished netlist, for Icarus.
//
// `chip_top` puts the netlist, called `chip_netlist` here, on the board of
// chip_bench.v, at the limits that examples/chip/README.md gives for the pins.
// `chip_as_fft` is that board with the ports of an FFT, to take its place in the
// testbench that comes with one. `chip_self_test_tb` starts the chip's own test instead.
`timescale 1ns / 1ps
`default_nettype none

module chip_top (
    input  wire        clk_PAD,
    input  wire        rst_n_PAD,
    input  wire [3:0]  input_PAD,
    inout  wire [37:0] bidir_PAD,
    inout  wire [3:0]  analog_PAD
);

    parameter INPUTS_CHANGE = `INPUTS_CHANGE; // after a rising clock edge, in ns
    localparam OUTPUTS_READ = 5;              // before the next one

    wire [3:0]  input_pins;
    wire [37:0] pins;
    reg  [16:0] late_data;
    reg         late_ready;
    reg  [17:0] early_data;
    reg         early_first;
    always @(bidir_PAD[16:0])  late_data   <= #INPUTS_CHANGE bidir_PAD[16:0];
    always @(bidir_PAD[35])    late_ready  <= #INPUTS_CHANGE bidir_PAD[35];
    // What the board sees at a clock edge is what the pin had before it.
    always @(pins[34:17])      early_data  <= #OUTPUTS_READ pins[34:17];
    always @(pins[36])         early_first <= #OUTPUTS_READ pins[36];

    // Icarus gives the pull resistors in the pads the strength of a normal driver
    // when it simulates the delays of wires. So the board has to be stronger.
    assign (supply1, supply0) input_pins  = input_PAD;
    assign (supply1, supply0) pins[16:0]  = late_data;
    assign (supply1, supply0) pins[35]    = late_ready;
    assign (supply1, supply0) pins[37]    = 1'b0;
    assign bidir_PAD[34:17] = early_data;
    assign bidir_PAD[36]    = early_first;

    chip_netlist u_netlist (
        .clk_PAD   (clk_PAD),
        .rst_n_PAD (rst_n_PAD),
        .input_PAD (input_pins),
        .bidir_PAD (pins),
        .analog_PAD(analog_PAD)
    );

`ifdef DELAYS
    initial $sdf_annotate(`DELAYS, u_netlist);
`endif

endmodule

module chip_as_fft (
    input  wire        clk,
    input  wire        rst,
    input  wire        i_valid,
    output wire        i_ready,
    input  wire [15:0] i_re,
    input  wire [15:0] i_im,
    output wire        o_valid,
    input  wire        o_ready,
    output wire        o_first,
    output wire [15:0] o_re,
    output wire [15:0] o_im
);

    // The chip needs a longer reset than an FFT.
    reg [2:0] clocks = 3'd0;
    always @(posedge clk) if (~&clocks) clocks <= clocks + 3'd1;

    chip_bench u_board (
        .clk    (clk),
        .rst    (rst | ~&clocks),
        .i_valid(i_valid),
        .i_ready(i_ready),
        .i_re   (i_re),
        .i_im   (i_im),
        .o_valid(o_valid),
        .o_ready(o_ready),
        .o_first(o_first),
        .o_re   (o_re),
        .o_im   (o_im)
    );

endmodule

module chip_self_test_tb;

    parameter PERIOD = 25; // of the clock, in ns

    reg         clk = 1'b0, rst = 1'b1;
    wire        o_valid, o_first;
    wire [31:0] signature;
    integer     clocks = 0, repeats = 0;

    always #(PERIOD / 2.0) clk = ~clk;
    initial #(7.1 * PERIOD) rst = 1'b0;

    chip_bench #(.TEST(1)) u_board (
        .clk(clk), .rst(rst), .i_valid(1'b0), .i_ready(), .i_re(16'd0), .i_im(16'd0), .o_valid(o_valid), .o_ready(1'b1),
        .o_first(o_first), .o_re(signature[31:16]), .o_im(signature[15:0])
    );

    always @(posedge clk) if (!rst) begin
        clocks = clocks + 1;
        if (o_valid !== 1'b0) begin
            $display("Signature %h, valid %b, first %b after %0d clocks", signature, o_valid, o_first, clocks);
            repeats = repeats + 1;
        end
        if (repeats == 3 || clocks == 19000) $finish(0);
    end

endmodule

`default_nettype wire
