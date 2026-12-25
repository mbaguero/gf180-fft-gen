// Single-port memory of 64, 128 or 256 words, built from the foundry's 8-bit
// wide 5 V SRAM macros side by side.
//
// Never raise `read` and `write` together. The word read is on `o_data` in the
// clock after the one with `read`, and only then. The macros take up to 8.5 ns
// in the slowest corner, so store it before calculating with it. Don't use the
// memory until it has seen a clock edge with both inputs low.
`default_nettype none

module gf180fft_sram #(
    parameter WIDTH        = 64,
    parameter ADDRESS_BITS = 6 // 6, 7 or 8
) (
    input  wire                    clk,
    input  wire                    read,
    input  wire                    write,
    input  wire [ADDRESS_BITS-1:0] addr,
    input  wire [WIDTH-1:0]        i_data,
    output wire [WIDTH-1:0]        o_data
);

    localparam MACROS = (WIDTH + 7) / 8;

    // The macros' enables are active low.
    wire off    = ~(read | write);
    wire read_n = ~write;

    wire [8*MACROS-1:0] d = {{(8 * MACROS - WIDTH){1'b0}}, i_data};
    // The last macro may have bits to spare.
    // verilator lint_off UNUSEDSIGNAL
    wire [8*MACROS-1:0] q;
    // verilator lint_on UNUSEDSIGNAL
    assign o_data = q[WIDTH-1:0];

    // Layout settings name each macro. An `else if` would add a level to the name
    // in some tools, so each size has an `if` of its own.
    genvar i;
    generate
        for (i = 0; i < MACROS; i = i + 1) begin : g_macro
            if (ADDRESS_BITS == 6) begin : g_64
                gf180mcu_fd_ip_sram__sram64x8m8wm1 u_sram (
                    .CLK(clk), .CEN(off), .GWEN(read_n), .WEN(8'h00), .A(addr), .D(d[8*i +: 8]), .Q(q[8*i +: 8])
                );
            end
            if (ADDRESS_BITS == 7) begin : g_128
                gf180mcu_fd_ip_sram__sram128x8m8wm1 u_sram (
                    .CLK(clk), .CEN(off), .GWEN(read_n), .WEN(8'h00), .A(addr), .D(d[8*i +: 8]), .Q(q[8*i +: 8])
                );
            end
            if (ADDRESS_BITS == 8) begin : g_256
                gf180mcu_fd_ip_sram__sram256x8m8wm1 u_sram (
                    .CLK(clk), .CEN(off), .GWEN(read_n), .WEN(8'h00), .A(addr), .D(d[8*i +: 8]), .Q(q[8*i +: 8])
                );
            end
            if (ADDRESS_BITS < 6 || ADDRESS_BITS > 8) begin : g_refuse
                // No such module exists, so every tool stops here with this name.
                gf180fft_sram_needs_ADDRESS_BITS_from_6_to_8 u_error ();
            end
        end
    endgenerate

endmodule

`default_nettype wire
