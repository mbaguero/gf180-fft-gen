// Records how often each pin in an FFT's netlist switches, for scripts/power.py.
//
// Usage: Vdut WIDTH HALF_PERIOD WARM_UP CLOCKS
//
// busy.vcd covers CLOCKS clocks with a random sample on each, after WARM_UP
// clocks of the same. idle.vcd covers as many clocks without samples, after the
// last ones have left the pipeline. The data pins change on every clock in both,
// and the receiver is always ready. HALF_PERIOD is half of the clock period in ps.
#include <cstdint>
#include <cstdlib>
#include <random>

#include "Vdut.h"
#include "verilated.h"
#include "verilated_vcd_c.h"

constexpr int DRAIN = 200;  // clocks, several times what the pipeline's registers need

int main(int argc, char** argv) {
    if (argc != 5) return 2;
    const int width = std::atoi(argv[1]), half_period = std::atoi(argv[2]);
    const int warm_up = std::atoi(argv[3]), clocks = std::atoi(argv[4]);

    Verilated::traceEverOn(true);
    Vdut dut;
    VerilatedVcdC trace;
    trace.set_time_unit("1ps");
    trace.set_time_resolution("1ps");
    dut.trace(&trace, 99);

    std::mt19937 random(1);
    uint64_t time = 0;
    auto run = [&](int count, bool valid) {
        for (int i = 0; i < count; ++i) {
            dut.i_valid = valid;
            dut.i_re = random() >> (32 - width);
            dut.i_im = random() >> (32 - width);
            for (int level : {0, 1}) {
                dut.clk = level;
                dut.eval();
                if (trace.isOpen()) trace.dump(time);
                time += half_period;
            }
        }
    };

    dut.o_ready = 1;
    dut.rst = 1;
    run(10, false);
    dut.rst = 0;
    run(warm_up, true);
    trace.open("busy.vcd");
    run(clocks, true);
    trace.close();
    run(DRAIN, false);
    trace.open("idle.vcd");
    run(clocks, false);
    trace.close();
}
