// Stands in for the template's chip_top, which connects the core to the pads.
// The nightly build of the example chip runs the same tests on the real one.
`default_nettype none

module chip_top (
    inout wire        clk_PAD,
    inout wire        rst_n_PAD,
    inout wire [3:0]  input_PAD,
    inout wire [37:0] bidir_PAD,
    inout wire [3:0]  analog_PAD
);

    wire        clk, rst_n;
    wire [3:0]  input_in, input_pu, input_pd;
    wire [37:0] bidir_in, bidir_out, bidir_oe, bidir_cs, bidir_sl, bidir_ie, bidir_pu, bidir_pd;

    gf180mcu_fd_io__in_s clk_pad   (.PAD(clk_PAD), .PU(1'b0), .PD(1'b0), .Y(clk));
    gf180mcu_fd_io__in_c rst_n_pad (.PAD(rst_n_PAD), .PU(1'b0), .PD(1'b0), .Y(rst_n));

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : inputs
            gf180mcu_fd_io__in_c pad (.PAD(input_PAD[i]), .PU(input_pu[i]), .PD(input_pd[i]), .Y(input_in[i]));
        end
        for (i = 0; i < 38; i = i + 1) begin : bidir
            gf180mcu_fd_io__bi_24t pad (
                .PAD(bidir_PAD[i]), .A(bidir_out[i]), .Y(bidir_in[i]), .OE(bidir_oe[i]), .IE(bidir_ie[i]),
                .CS(bidir_cs[i]), .SL(bidir_sl[i]), .PU(bidir_pu[i]), .PD(bidir_pd[i])
            );
        end
    endgenerate

    chip_core i_chip_core (
        .clk      (clk),
        .rst_n    (rst_n),
        .input_in (input_in),
        .input_pu (input_pu),
        .input_pd (input_pd),
        .bidir_in (bidir_in),
        .bidir_out(bidir_out),
        .bidir_oe (bidir_oe),
        .bidir_cs (bidir_cs),
        .bidir_sl (bidir_sl),
        .bidir_ie (bidir_ie),
        .bidir_pu (bidir_pu),
        .bidir_pd (bidir_pd),
        .analog   (analog_PAD)
    );

endmodule

`default_nettype wire
