// Ports of the foundry's 5 V SRAM macros, for lint and synthesis. The macros
// themselves come with the process files. Leave this file out of simulations,
// which need a model that stores data.
`default_nettype none
// verilator lint_off DECLFILENAME
// verilator lint_off UNDRIVEN
// verilator lint_off UNUSEDSIGNAL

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
endmodule

// verilator lint_on UNUSEDSIGNAL
// verilator lint_on UNDRIVEN
// verilator lint_on DECLFILENAME
`default_nettype wire
