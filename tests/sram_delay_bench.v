// Runs the SRAM delay line next to the flip-flop version, clock by clock.
//
// The last line printed counts what happened. Every problem prints a line with
// ERROR in it.
`timescale 1ns / 1ps
`default_nettype none

module sram_delay_bench;

    parameter WIDTH  = 32;
    parameter DEPTH  = 128;
    parameter CLOCKS = 20000;

    reg              clk = 1'b0;
    reg              rst = 1'b1;
    reg              en  = 1'b0;
    reg  [WIDTH-1:0] i_data = {WIDTH{1'b0}};
    wire [WIDTH-1:0] o_data, expected;

    always #12.5 clk = ~clk;

    gf180fft_sram_delay #(.WIDTH(WIDTH), .DEPTH(DEPTH)) u_sram (
        .clk(clk), .rst(rst), .en(en), .i_data(i_data), .o_data(o_data)
    );
    gf180fft_delay #(.WIDTH(WIDTH), .DEPTH(DEPTH), .LATCHES(0)) u_flip_flops (
        .clk(clk), .rst(rst), .en(en), .i_data(i_data), .o_data(expected)
    );

    // Inputs keep one style for a random stretch of up to 1024 clocks.
    integer seed, stretch = 0, style = 0, reset_left = 3, elapsed = 0, clocks = 0;

    function integer pick(input integer limit);
        pick = $unsigned($random(seed)) % limit;
    endfunction

    always @(posedge clk) begin
        if (stretch == 0) begin
            stretch <= 1 + pick(1 << pick(11));
            style   <= pick(6);
            if (pick(8) == 0) reset_left = 1 + pick(3);
        end else stretch <= stretch - 1;
        elapsed = elapsed + 1;
        if (elapsed == 10000) begin // one long pause, whatever the seed
            stretch <= 600;
            style   <= 2;
        end
        rst <= reset_left != 0;
        if (reset_left != 0) reset_left = reset_left - 1;
        case (style)
            0, 1:    en <= 1'b1;
            2:       en <= 1'b0;
            3:       en <= ~en;
            4:       en <= pick(2) == 0;
            default: en <= pick(8) == 0;
        endcase
        i_data <= {$random(seed), $random(seed)};
    end

    integer accepted = 0; // words since the last reset
    integer pause = 0;    // clocks since `en` was high
    integer compared = 0, wraps = 0, resets = 0, resets_after_read = 0;
    integer pauses_after_read = 0, pauses_after_write = 0, longest_pause = 0;
    reg     was_read = 1'b0, was_write = 1'b0;

    always @(posedge clk) begin
        if (u_sram.read & u_sram.write) $display("ERROR: reads and writes at once");
        if ((u_sram.read | u_sram.write) & (rst | ~en)) $display("ERROR: uses the memory without a new word");

        if (accepted >= DEPTH) begin
            compared = compared + 1;
            if (o_data !== expected) $display("ERROR: clock %0d gives %h, not %h", clocks, o_data, expected);
        end
        if (rst) begin
            if (accepted != 0) resets = resets + 1;
            if (was_read) resets_after_read = resets_after_read + 1;
            accepted = 0;
        end else if (en) begin
            accepted = accepted + 1;
            if (accepted % DEPTH == 0) wraps = wraps + 1;
        end
        pause = en ? 0 : pause + 1;
        if (pause > longest_pause) longest_pause = pause;
        if (was_read & ~en) pauses_after_read = pauses_after_read + 1;
        if (was_write & ~en) pauses_after_write = pauses_after_write + 1;
        was_read  = u_sram.read;
        was_write = u_sram.write;

        clocks = clocks + 1;
        if (clocks == CLOCKS) begin
            $display(
                "DONE compared=%0d wraps=%0d resets=%0d resets_after_read=%0d pauses_after_read=%0d pauses_after_write=%0d longest_pause=%0d",
                compared, wraps, resets, resets_after_read, pauses_after_read, pauses_after_write, longest_pause
            );
            $finish;
        end
    end

    initial if (!$value$plusargs("seed=%d", seed)) seed = 1;

endmodule

`default_nettype wire
