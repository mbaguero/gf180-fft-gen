// Self-checking test of a 64-point FFT with 8 bits on the iCEBreaker board.
//
// The board makes random frames, sends them through the FFT with random gaps
// and stalls, and adds up every result. After 2^LOG_FRAMES frames, the sums must
// match EXPECTED, which build.py gets from the reference model.
//
// The green LED blinks while the test runs, and stays on if it passes. The red
// one comes on if it fails or takes too long. The button starts the next test. If
// it is pressed while a test runs, one bit of one result changes, and this test
// must fail.
`default_nettype none

module icebreaker #(
    parameter        LOG_FRAMES = 20,
    parameter [63:0] EXPECTED   = 64'd0,
    parameter        LOG_BOUNCE = 18 // the button is read every 2^LOG_BOUNCE clocks, 22 ms at 12 MHz
) (
    input  wire CLK,
    input  wire BTN_N,
    output wire LEDR_N,
    output wire LEDG_N
);

    localparam LOG_SAMPLES = LOG_FRAMES + 6;

    // Marsaglia's xorshift generator. It takes every value but 0.
    function [31:0] shuffle(input [31:0] x);
        begin
            shuffle = x ^ (x << 13);
            shuffle = shuffle ^ (shuffle >> 17);
            shuffle = shuffle ^ (shuffle << 5);
        end
    endfunction

    // All registers start at 0 when the board loads its configuration.
    reg [3:0]            awake = 4'd0;
    reg [LOG_BOUNCE-1:0] pause = 0;
    reg [1:0]            button = 2'd0;
    reg                  pressed = 1'b0;
    reg                  restart = 1'b0;
    reg                  armed = 1'b0;
    reg                  done = 1'b0;
    reg                  rst = 1'b1;

    // Contacts bounce for a few milliseconds, so look at the button less often.
    always @(posedge CLK) begin
        button <= {button[0], ~BTN_N};
        pause  <= pause + 1'b1;
        if (&pause) pressed <= button[1];
    end

    // A new test starts when the button is let go. A press that began before the
    // end of the last test doesn't count.
    always @(posedge CLK) begin
        if (!(&awake)) awake <= awake + 4'd1;
        if (rst)           armed <= 1'b0;
        else if (~pressed) armed <= done;
        if (~pressed)          restart <= 1'b0;
        else if (done & armed) restart <= 1'b1;
        rst <= restart | ~(&awake);
    end

    // Input: random samples. In half of the frames, they get smaller by one bit
    // from frame to frame. In the other half, all have the largest or smallest value.
    reg  [31:0] random;
    reg  [9:0]  sent;
    reg         i_valid;
    wire        i_ready;
    wire        loud  = sent[9];
    wire [2:0]  level = sent[8:6];
    wire [7:0]  quiet_re = $signed(random[31:24]) >>> level;
    wire [7:0]  quiet_im = $signed(random[23:16]) >>> level;
    wire [7:0]  i_re = loud ? {random[0], {7{~random[0]}}} : quiet_re;
    wire [7:0]  i_im = loud ? {random[1], {7{~random[1]}}} : quiet_im;

    // Gaps and stalls: none, gaps in the input, stalls at the output, or both,
    // each for 2048 clocks.
    reg [31:0]            chance;
    reg [LOG_SAMPLES+1:0] elapsed;
    reg                   o_ready;
    wire                  gaps   = elapsed[11];
    wire                  stalls = elapsed[12];

    always @(posedge CLK) begin
        if (rst) begin
            random  <= 32'd1;
            chance  <= 32'd2;
            sent    <= 10'd0;
            elapsed <= 0;
            i_valid <= 1'b0;
            o_ready <= 1'b0;
        end else begin
            chance  <= shuffle(chance);
            elapsed <= elapsed + 1'b1;
            o_ready <= ~(stalls & chance[31]);
            if (~i_valid | i_ready) i_valid <= ~(gaps & chance[30]);
            if (i_valid & i_ready) begin
                random <= shuffle(random);
                sent   <= sent + 10'd1;
            end
        end
    end

    wire       o_valid, o_first;
    wire [7:0] o_re, o_im;

    fft64 u_fft (
        .clk(CLK), .rst(rst),
        .i_valid(i_valid), .i_ready(i_ready), .i_re(i_re), .i_im(i_im),
        .o_valid(o_valid), .o_ready(o_ready), .o_first(o_first), .o_re(o_re), .o_im(o_im)
    );

    // Output: a sum of all results, and a sum of the sums, which depends on their order.
    reg [LOG_SAMPLES:0] received;
    reg [31:0]          sum, sum_of_sums;
    reg                 spoiled, passed;
    wire                last = received[LOG_SAMPLES];
    wire                spoil = pressed & ~spoiled;

    always @(posedge CLK) begin
        if (rst) begin
            received    <= 0;
            sum         <= 32'd0;
            sum_of_sums <= 32'd0;
            spoiled     <= 1'b0;
            passed      <= 1'b0;
            done        <= 1'b0;
        end else if (last | (&elapsed)) begin
            if (~done) passed <= last & ({sum_of_sums, sum} == EXPECTED);
            done <= 1'b1;
        end else if (~done & o_valid & o_ready) begin
            received    <= received + 1'b1;
            sum         <= sum + {15'd0, o_first, o_re, o_im[7:1], o_im[0] ^ spoil};
            sum_of_sums <= sum_of_sums + sum;
            spoiled     <= spoiled | pressed;
        end
    end

    assign LEDG_N = done ? ~passed : ~received[LOG_SAMPLES-4];
    assign LEDR_N = ~(done & ~passed);

endmodule

`default_nettype wire
