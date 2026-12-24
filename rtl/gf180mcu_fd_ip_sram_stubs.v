// Stand-ins for the foundry's 5 V SRAM macros, for lint, synthesis and simple
// simulations. The macros themselves come with the process files.
//
// Yosys sees only the ports, because the modules are marked as black boxes. In
// simulation they store data, but they don't report wrong use or check timing.
`default_nettype none
// verilator lint_off DECLFILENAME

(* blackbox *)
module gf180mcu_fd_ip_sram__sram64x8m8wm1 (
    input  wire       CLK,
    input  wire       CEN,
    input  wire       GWEN,
    input  wire [7:0] WEN,
    input  wire [5:0] A,
    input  wire [7:0] D,
    output wire [7:0] Q
);
    reg [7:0] words [0:63];
    reg [7:0] held;
    assign Q = held;
    always @(posedge CLK) if (!CEN) begin
        if (GWEN) held <= words[A];
        else words[A] <= (D & ~WEN) | (words[A] & WEN);
    end
endmodule

(* blackbox *)
module gf180mcu_fd_ip_sram__sram128x8m8wm1 (
    input  wire       CLK,
    input  wire       CEN,
    input  wire       GWEN,
    input  wire [7:0] WEN,
    input  wire [6:0] A,
    input  wire [7:0] D,
    output wire [7:0] Q
);
    reg [7:0] words [0:127];
    reg [7:0] held;
    assign Q = held;
    always @(posedge CLK) if (!CEN) begin
        if (GWEN) held <= words[A];
        else words[A] <= (D & ~WEN) | (words[A] & WEN);
    end
endmodule

(* blackbox *)
module gf180mcu_fd_ip_sram__sram256x8m8wm1 (
    input  wire       CLK,
    input  wire       CEN,
    input  wire       GWEN,
    input  wire [7:0] WEN,
    input  wire [7:0] A,
    input  wire [7:0] D,
    output wire [7:0] Q
);
    reg [7:0] words [0:255];
    reg [7:0] held;
    assign Q = held;
    always @(posedge CLK) if (!CEN) begin
        if (GWEN) held <= words[A];
        else words[A] <= (D & ~WEN) | (words[A] & WEN);
    end
endmodule

// verilator lint_on DECLFILENAME
`default_nettype wire
