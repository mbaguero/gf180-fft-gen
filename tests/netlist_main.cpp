// Streams samples through an FFT with random gaps and stalls.
//
// Usage: Vdut SEED DRAIN < samples > results
//
// Each input line is a sample, "re im", or the word "reset". Each output line
// is a result accepted after the last reset, "first re im". The sides pause in
// bursts that are random but repeatable. After the last sample, the receiver
// stays ready for DRAIN clocks.
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>

#include "Vdut.h"
#include "verilated.h"

// Alternates between running and pausing for random numbers of clocks.
class Side {
  public:
    explicit Side(unsigned seed) : random_(seed) {}
    bool runs() {
        if (left_ == 0) {
            running_ = !running_;
            left_ = 1 + random_() % (running_ ? 200 : 40);
        }
        --left_;
        return running_;
    }

  private:
    std::mt19937 random_;
    unsigned left_ = 0;
    bool running_ = false;
};

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    const unsigned seed = std::strtoul(argv[1], nullptr, 10);
    const unsigned drain = std::strtoul(argv[2], nullptr, 10);
    Side sender(seed), receiver(seed + 1);
    Vdut dut;
    std::string results;

    // Runs one clock with the inputs already set. Returns whether the sample moved.
    auto clock = [&](bool ready) {
        dut.o_ready = ready;
        dut.clk = 0;
        dut.eval();
        const bool taken = !dut.rst && dut.i_valid && dut.i_ready;
        if (!dut.rst && dut.o_valid && ready) {
            results += std::to_string(dut.o_first) + " " + std::to_string(dut.o_re) + " " +
                       std::to_string(dut.o_im) + "\n";
        }
        dut.clk = 1;
        dut.eval();
        return taken;
    };

    char line[64];
    while (std::fgets(line, sizeof line, stdin)) {
        unsigned re, im;
        if (std::sscanf(line, "%u %u", &re, &im) != 2) {
            dut.rst = 1;
            dut.i_valid = 0;
            for (int i = 0; i < 10; ++i) clock(false);
            dut.rst = 0;
            results.clear();
            continue;
        }
        dut.i_valid = 0;
        while (!sender.runs()) clock(receiver.runs());
        dut.i_valid = 1;
        dut.i_re = re;
        dut.i_im = im;
        // A design that never takes the sample fails instead of hanging.
        for (unsigned waited = 0; !clock(receiver.runs()); ++waited) {
            if (waited > 100000) {
                std::fputs("stuck: i_ready never rose\n", stderr);
                return 1;
            }
        }
    }
    dut.i_valid = 0;
    for (unsigned i = 0; i < drain; ++i) clock(true);
    std::fputs(results.c_str(), stdout);
    dut.final();
}
