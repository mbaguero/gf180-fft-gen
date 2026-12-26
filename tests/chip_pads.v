// The pads, the fillers between them, and the ID cells, as far as they matter in chip_bench.v.
`default_nettype none

module gf180mcu_fd_io__in_c (input wire PAD, input wire PU, input wire PD, output wire Y);
    assign Y = PAD;
endmodule

module gf180mcu_fd_io__in_s (input wire PAD, input wire PU, input wire PD, output wire Y);
    assign Y = PAD;
endmodule

module gf180mcu_fd_io__bi_24t (
    inout  wire PAD,
    input  wire A,
    input  wire OE,
    input  wire IE,
    input  wire CS,
    input  wire SL,
    input  wire PU,
    input  wire PD,
    output wire Y
);
    assign PAD = OE ? A : 1'bz;
    assign Y   = IE & PAD;
endmodule

module gf180mcu_fd_io__asig_5p0 (inout wire ASIG5V); endmodule
module gf180mcu_fd_io__dvdd; endmodule
module gf180mcu_fd_io__dvss; endmodule
module gf180mcu_fd_io__cor; endmodule
module gf180mcu_fd_io__fill1; endmodule
module gf180mcu_fd_io__fill5; endmodule
module gf180mcu_fd_io__fill10; endmodule
module gf180mcu_fd_io__fillnc; endmodule
module gf180mcu_ws_ip__qrcode_id; endmodule
module gf180mcu_ws_ip__shuttle_id; endmodule
module gf180mcu_ws_ip__project_id; endmodule
module gf180mcu_ws_ip__marker; endmodule
module gf180mcu_ws_ip__logo; endmodule

`default_nettype wire
