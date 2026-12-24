// The foundry's SRAM macros for simulation, stricter than the real ones.
//
// The design gets its data from `strict_sram`. Next to it runs the vendor's own
// model, with the same inputs, and the two must agree on every bit that the
// strict model promises. The strict model differs in three ways:
//
// - The output holds the word read for one clock. After any other clock it is
//   unknown, although the datasheet says that it holds its value.
// - Reading a bit that was never written is an error.
// - So is an access before the first clock with CEN high, which the datasheet
//   forbids, or with an unknown enable or address.
//
// `test_sram_delay.py` renames the vendor's modules to `vendor_sram64` and so
// on, because the design uses their real names. It changes nothing else.
`timescale 1ns / 1ps
`default_nettype none

module strict_sram #(
    parameter ADDRESS_BITS = 6
) (
    input  wire                    CLK,
    input  wire                    CEN,
    input  wire                    GWEN,
    input  wire [7:0]              WEN,
    input  wire [ADDRESS_BITS-1:0] A,
    input  wire [7:0]              D,
    output reg  [7:0]              Q,
    input  wire [7:0]              vendor_q
);

    reg [7:0] mem [0:(1<<ADDRESS_BITS)-1];
    reg [7:0] written [0:(1<<ADDRESS_BITS)-1];
    reg       was_off = 1'b0;
    integer   i;

    initial for (i = 0; i < (1 << ADDRESS_BITS); i = i + 1) written[i] = 8'h00;

    always @(posedge CLK) begin
        for (i = 0; i < 8; i = i + 1)
            if (Q[i] !== 1'bx && Q[i] !== vendor_q[i]) $display("ERROR: %m differs from the vendor's model");
        Q <= 8'hxx;
        if (CEN === 1'b1) was_off = 1'b1;
        else if (CEN !== 1'b0) $display("ERROR: %m has an unknown CEN");
        else if (!was_off) $display("ERROR: %m is used before a clock with CEN high");
        else if (^{GWEN, A} === 1'bx) $display("ERROR: %m has an unknown GWEN or A");
        else if (GWEN) begin
            if (written[A] !== 8'hff) $display("ERROR: %m reads address %0d, which was not written", A);
            Q <= mem[A];
        end else if (^WEN === 1'bx) $display("ERROR: %m has an unknown WEN");
        else begin
            for (i = 0; i < 8; i = i + 1) if (!WEN[i]) mem[A][i] = D[i];
            written[A] = written[A] | ~WEN;
        end
    end

endmodule

// The vendor's model looks at its inputs until 0.2 ns after the clock edge. The
// design's registers change right at the edge, so its inputs arrive 1 ns late.
`define SRAM(NAME, VENDOR, BITS) \
module NAME ( \
    input  wire                    CLK, \
    input  wire                    CEN, \
    input  wire                    GWEN, \
    input  wire [7:0]              WEN, \
    input  wire [BITS-1:0]         A, \
    input  wire [7:0]              D, \
    output wire [7:0]              Q \
); \
    wire                    #1 late_cen  = CEN; \
    wire                    #1 late_gwen = GWEN; \
    wire [7:0]              #1 late_wen  = WEN; \
    wire [BITS-1:0]         #1 late_a    = A; \
    wire [7:0]              #1 late_d    = D; \
    wire [7:0]              vendor_q; \
    strict_sram #(.ADDRESS_BITS(BITS)) u_strict ( \
        .CLK(CLK), .CEN(CEN), .GWEN(GWEN), .WEN(WEN), .A(A), .D(D), .Q(Q), .vendor_q(vendor_q) \
    ); \
    VENDOR u_vendor ( \
        .CLK(CLK), .CEN(late_cen), .GWEN(late_gwen), .WEN(late_wen), .A(late_a), .D(late_d), .Q(vendor_q), .VDD(), .VSS() \
    ); \
endmodule

`SRAM(gf180mcu_fd_ip_sram__sram64x8m8wm1, vendor_sram64, 6)
`SRAM(gf180mcu_fd_ip_sram__sram128x8m8wm1, vendor_sram128, 7)
`SRAM(gf180mcu_fd_ip_sram__sram256x8m8wm1, vendor_sram256, 8)

`default_nettype wire
