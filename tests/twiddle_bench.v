// Compares the factors of a block with those in the file `factors.hex`.
//
// `sincos` is the generated table. What `gf180fft_twiddle` does depends only on
// how many factors were taken since the last reset, because it has no other
// input. So this goes through all of them, with and without pauses, and then
// resets it in many places.
//
// The last line printed counts the comparisons. Every problem prints a line with
// ERROR in it.
`timescale 1ns / 1ps
`default_nettype none

module twiddle_bench;

    parameter WIDTH       = 16;
    parameter INDEX_WIDTH = 6;

    localparam SIZE = 1 << INDEX_WIDTH;

    reg                    clk = 1'b0;
    reg                    rst, next;
    wire [INDEX_WIDTH-3:0] entry;
    wire [WIDTH-1:0]       cos, sin, re, im;
    reg  [2*WIDTH-1:0]     factors [0:SIZE-1];

    sincos u_table (.i_entry(entry), .o_cos(cos), .o_sin(sin));
    gf180fft_twiddle #(.WIDTH(WIDTH), .INDEX_WIDTH(INDEX_WIDTH)) u_twiddle (
        .clk(clk), .rst(rst), .i_next(next), .o_entry(entry), .i_cos(cos), .i_sin(sin), .o_re(re), .o_im(im)
    );

    integer n, stop, compared = 0;

    task clock(input reset, input take);
        begin
            rst  = reset;
            next = take;
            #1 clk = 1'b1;
            #1 clk = 1'b0;
        end
    endtask

    task compare(input integer taken);
        begin
            compared = compared + 1;
            if ({re, im} !== factors[taken % SIZE])
                $display("ERROR: after %0d factors comes %h, not %h", taken, {re, im}, factors[taken % SIZE]);
        end
    endtask

    initial begin
        $readmemh("factors.hex", factors);
        clock(1'b1, 1'b0);
        for (n = 0; n < 2 * SIZE; n = n + 1) begin
            compare(n);
            clock(1'b0, 1'b1);
        end
        clock(1'b1, 1'b1);
        for (n = 0; n < SIZE + 3; n = n + 1) begin
            compare(n);
            clock(1'b0, 1'b0);
            compare(n);
            clock(1'b0, 1'b0);
            compare(n);
            clock(1'b0, 1'b1);
        end
        for (stop = 1; stop < SIZE; stop = stop + 1 + SIZE / 32) begin
            clock(1'b1, stop[0]);
            for (n = 0; n < stop; n = n + 1) clock(1'b0, 1'b1);
            compare(stop);
            clock(1'b1, stop[1]);
            for (n = 0; n < 4; n = n + 1) begin
                compare(n);
                clock(1'b0, 1'b1);
            end
        end
        $display("DONE compared=%0d", compared);
        $finish;
    end

endmodule

`default_nettype wire
