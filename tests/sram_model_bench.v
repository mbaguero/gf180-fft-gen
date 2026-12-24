// Holds the strict SRAM model to the vendor's with random accesses, including
// partial writes, which the delay line never makes. The strict model does the
// comparing. `+misuse=N` makes one kind of mistake instead, which it must report.
`timescale 1ns / 1ps
`default_nettype none

module sram_model_bench;

    parameter ADDRESS_BITS = 6;
    localparam WORDS = 1 << ADDRESS_BITS;

    reg                     clk = 1'b0;
    reg                     off = 1'b1;
    reg                     read = 1'b0;
    reg  [7:0]              keep = 8'h00;
    reg  [ADDRESS_BITS-1:0] a = 0;
    reg  [7:0]              d = 8'h00;
    wire [7:0]              q;
    reg                     was_read = 1'b0;
    integer                 seed = 1, clocks = 0, reads = 0, misuse;

    always #12.5 clk = ~clk;

    generate
        if (ADDRESS_BITS == 6) begin : g_64
            gf180mcu_fd_ip_sram__sram64x8m8wm1 u_sram (.CLK(clk), .CEN(off), .GWEN(read), .WEN(keep), .A(a), .D(d), .Q(q));
        end else if (ADDRESS_BITS == 7) begin : g_128
            gf180mcu_fd_ip_sram__sram128x8m8wm1 u_sram (.CLK(clk), .CEN(off), .GWEN(read), .WEN(keep), .A(a), .D(d), .Q(q));
        end else begin : g_256
            gf180mcu_fd_ip_sram__sram256x8m8wm1 u_sram (.CLK(clk), .CEN(off), .GWEN(read), .WEN(keep), .A(a), .D(d), .Q(q));
        end
    endgenerate

    always @(posedge clk) begin
        // Q must be known in the clock after a read and unknown in all others.
        if (clocks > 1 && was_read !== (^q !== 1'bx)) $display("ERROR: Q is %b in clock %0d", q, clocks);
        if (was_read) reads = reads + 1;
        was_read <= ~off & read;

        d <= $random(seed);
        if (clocks < WORDS) begin // write every word once
            {off, read, keep} <= 10'h000;
            a <= clocks;
        end else begin
            off  <= $random(seed);
            read <= $random(seed);
            keep <= $random(seed);
            a    <= $random(seed);
        end
        clocks = clocks + 1;
        if (clocks == 10 * WORDS) begin
            $display("DONE reads=%0d", reads);
            $finish;
        end
    end

    initial begin
        if (!$value$plusargs("misuse=%d", misuse)) misuse = 0;
        case (misuse)
            1: force off = 1'b0; // no clock with CEN high before the first access
            2: #1000 force off = 1'bx;
            3: begin #1000 force off = 1'b0; force read = 1'bx; end
            4: begin #1000 force off = 1'b0; force a = {ADDRESS_BITS{1'bx}}; end
            5: begin #100 force off = 1'b0; force read = 1'b1; force a = WORDS - 1; end // not written yet
            default: ;
        endcase
    end

endmodule

`default_nettype wire
