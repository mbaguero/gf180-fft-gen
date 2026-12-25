// Prints valid and ready of every link of a 64-point FFT, once per clock. The
// FFT's own input comes last.
//
// By then the FFT has been streaming for a while. The sender pauses for 4
// clocks, and later the receiver for 12.
`timescale 1ns / 1ps
`default_nettype none

module handshake_bench;

    localparam START = 400;

    reg         clk     = 1'b0;
    reg         rst     = 1'b1;
    reg         i_valid = 1'b0;
    reg         o_ready = 1'b1;
    reg  [15:0] sample  = 16'd1;
    wire        i_ready;
    integer     clock   = -START;

    fft64 dut (
        .clk(clk), .rst(rst),
        .i_valid(i_valid), .i_ready(i_ready), .i_re(sample), .i_im(~sample),
        .o_valid(), .o_ready(o_ready), .o_first(), .o_re(), .o_im()
    );

    always #12.5 clk = ~clk;

    always @(posedge clk) if (i_valid & i_ready) sample <= sample * 16'd25173 + 16'd13849;

    always @(negedge clk) begin
        rst     = clock < 2 - START;
        i_valid = ~rst & ~(clock >= 4 && clock < 8);
        o_ready = ~(clock >= 36 && clock < 48);
        #1;
        if (clock >= 0) $display("%b%b %b%b", dut.valid, i_valid, dut.ready, i_ready);
        if (clock == 63) $finish;
        clock = clock + 1;
    end

endmodule

`default_nettype wire
