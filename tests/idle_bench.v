// Runs an FFT, named by the macro FFT, and then gives it no more samples while its
// data pins keep changing. `test_idle.py` replaces the design by a netlist with
// clock gates.
`default_nettype none
`timescale 1ns / 1ps

module idle_bench;

    reg         clk     = 1'b0;
    reg         rst     = 1'b1;
    reg         i_valid = 1'b0;
    reg  [31:0] i_data  = 32'd0;
    reg         idle    = 1'b0; // every sample has left, except those that wait for the next frame
    wire        i_ready, o_valid, o_first;
    wire [15:0] o_re, o_im;

    `FFT u_fft (
        .clk    (clk),
        .rst    (rst),
        .i_valid(i_valid),
        .i_ready(i_ready),
        .i_re   (i_data[31:16]),
        .i_im   (i_data[15:0]),
        .o_valid(o_valid),
        .o_ready(1'b1),
        .o_first(o_first),
        .o_re   (o_re),
        .o_im   (o_im)
    );

    always #12.5 clk = ~clk;
    always @(negedge clk) i_data = $random;

    initial begin
        repeat (3) @(negedge clk);
        rst     = 1'b0;
        i_valid = 1'b1;
        repeat (64) @(negedge clk);
        i_valid = 1'b0;
        repeat (32) @(negedge clk);
        idle    = 1'b1;
        repeat (16) @(negedge clk);
        $finish;
    end

endmodule

// The enable passes while the clock is low and holds while it is high.
module gf180mcu_fd_sc_mcu7t5v0__icgtp_4 (
    input  wire TE,
    input  wire E,
    input  wire CLK,
    output wire Q
);

    reg enable;
    always @* if (!CLK) enable = E | TE;
    assign Q = CLK & enable;

    always @(posedge Q) $display("%s %m", idle_bench.idle ? "idle" : "busy");

endmodule

`default_nettype wire
