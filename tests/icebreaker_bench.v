// Runs the test for the iCEBreaker board and uses its button like a person would.
//
// Prints a line for each finished test: which LEDs are on, and how often the
// green one lit up before.
`timescale 1ns / 1ps
`default_nettype none

module icebreaker_bench;

    parameter        LOG_FRAMES = 6;
    parameter        LOG_BOUNCE = 6;
    parameter [63:0] EXPECTED   = 64'd0;
    parameter        TESTS      = 4;

    reg  clk = 1'b0, up = 1'b1;
    wire red_off, green_off;

    always #41.667 clk = ~clk; // 12 MHz

`ifdef MAPPED
    icebreaker u_board (.CLK(clk), .BTN_N(up), .LEDR_N(red_off), .LEDG_N(green_off));
`else
    icebreaker #(.LOG_FRAMES(LOG_FRAMES), .EXPECTED(EXPECTED), .LOG_BOUNCE(LOG_BOUNCE)) u_board (
        .CLK(clk), .BTN_N(up), .LEDR_N(red_off), .LEDG_N(green_off)
    );
`endif

    // The LEDs stay as they are for much longer than a blink once a test is over.
    localparam QUIET = 64 << LOG_FRAMES;

    integer blinks = 0, steady = 0, clocks = 0;
    reg     was_red_off = 1'b1, was_green_off = 1'b1;

    always @(posedge clk) begin
        clocks <= clocks + 1;
        steady <= {red_off, green_off} === {was_red_off, was_green_off} ? steady + 1 : 0;
        if (was_green_off & ~green_off) blinks = blinks + 1;
        was_red_off   <= red_off;
        was_green_off <= green_off;
    end

    task verdict;
        begin
            @(negedge clk) steady = 0;
            blinks = 0;
            // A test takes 64 clocks for a frame at best, and is given 256.
            repeat (300 << LOG_FRAMES) @(negedge clk);
            wait (steady > QUIET);
            $display("red %b, green %b, blinks %0d", ~red_off, ~green_off, blinks);
        end
    endtask

    task press; // for a few looks of the board at its button. The contact bounces.
        begin
            repeat (3) begin
                up = 1'b0; repeat (3) @(negedge clk);
                up = 1'b1; repeat (2) @(negedge clk);
            end
            up = 1'b0; repeat (5 << LOG_BOUNCE) @(negedge clk);
            repeat (3) begin
                up = 1'b1; repeat (2) @(negedge clk);
                up = 1'b0; repeat (3) @(negedge clk);
            end
            up = 1'b1; repeat (3 << LOG_BOUNCE) @(negedge clk);
        end
    endtask

    initial begin
        verdict;                          // the test after power-up
        if (TESTS > 1) begin
            press; verdict;               // another one
            press; press; verdict;        // a press during the test spoils a result
            press; verdict;               // and the next test is fine again
        end
        $finish;
    end

endmodule
