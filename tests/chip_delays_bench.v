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

    reg  [16:0] late_data;
    reg         late_ready;
    reg  [17:0] early_data;
    reg         early_first;
    wire [17:0] data;
    wire        first;
    always @(bidir_PAD[16:0]) late_data   <= #INPUTS_CHANGE bidir_PAD[16:0];
    always @(bidir_PAD[35])   late_ready  <= #INPUTS_CHANGE bidir_PAD[35];
    // What the board sees at a clock edge is what the pin had before it.
    always @(data)            early_data  <= #OUTPUTS_READ data;
    always @(first)           early_first <= #OUTPUTS_READ first;
    assign bidir_PAD[34:17] = early_data;
    assign bidir_PAD[36]    = early_first;

    // A pad also holds its pin with a weak resistor. As soon as a pad has timing
    // paths, Icarus gives this the strength of a normal driver. So the board has to
    // be stronger. Icarus forgets the strength of a pin that is part of a bus, or
    // that shares its assignment with others.
    wire i16, i15, i14, i13, i12, i11, i10, i9, i8, i7, i6, i5, i4, i3, i2, i1, i0, ready, unused;
    assign (supply1, supply0)
        i16 = late_data[16], i15 = late_data[15], i14 = late_data[14], i13 = late_data[13],
        i12 = late_data[12], i11 = late_data[11], i10 = late_data[10], i9 = late_data[9],
        i8 = late_data[8], i7 = late_data[7], i6 = late_data[6], i5 = late_data[5],
        i4 = late_data[4], i3 = late_data[3], i2 = late_data[2], i1 = late_data[1],
        i0 = late_data[0], ready = late_ready, unused = 1'b0;

    chip_netlist u_netlist (
        .clk_PAD   (clk_PAD),
        .rst_n_PAD (rst_n_PAD),
        .input_PAD (input_PAD),
        .bidir_PAD ({
            unused, first, ready, data, i16, i15, i14, i13, i12, i11, i10, i9, i8, i7, i6, i5, i4, i3, i2, i1, i0
        }),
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
