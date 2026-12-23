// Reads one input per clock from standard input, as "rst valid re im".
// Prints every valid output after the last reset, as "first re im".
#include <cstdio>
#include <string>

#include "Vdut.h"
#include "verilated.h"

int main() {
    Vdut dut;
    std::string outputs;
    unsigned rst, valid, re, im;
    while (std::scanf("%u %u %u %u", &rst, &valid, &re, &im) == 4) {
        dut.rst = rst;
        dut.i_valid = valid;
        dut.i_re = re;
        dut.i_im = im;
        dut.clk = 0;
        dut.eval();
        dut.clk = 1;
        dut.eval();
        if (rst) {
            outputs.clear();
        } else if (dut.o_valid) {
            outputs += std::to_string(dut.o_first) + " " + std::to_string(dut.o_re) + " " +
                       std::to_string(dut.o_im) + "\n";
        }
    }
    std::fputs(outputs.c_str(), stdout);
    dut.final();
}
