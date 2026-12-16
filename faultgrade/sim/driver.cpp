// Copyright faultgrade contributors.
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0

// The main program of every simulator: clock, reset, stuck-at fault injection,
// and the reports of the testbench. It knows the testbench by its three ports
// and the functions of faultgrade_pkg.sv, and nothing of the design.
//
// A fault is a single bit of one signal held at 0 or 1. The signal has to be
// marked `forceable` when the model is verilated (a .vlt file does that); the
// bit is then forced through VPI, with vpi_put_value and vpiForceFlag.
//
// Every line this program prints about the run starts with "FG " followed by
// an event name and key=value fields, so one parser can read any run.

#include "Vfaultgrade.h"
#include "verilated.h"
#include "verilated_vpi.h"

#include <chrono>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

// The module name of the testbench; the build defines it.
#define FG_STRING_(x) #x
#define FG_STRING(x) FG_STRING_(x)

namespace {

const std::string kTop = "TOP." FG_STRING(FAULTGRADE_TOP) ".";

// The values of faultgrade_status, as in faultgrade_pkg.sv.
constexpr uint32_t kInject = 0x494e4a54;
constexpr uint32_t kPass = 0x50415353;
constexpr uint32_t kFail = 0x4641494c;
constexpr uint32_t kTrap = 0x54524150;

struct Options {
    std::string signal;       // hierarchical name below the testbench top
    int bit = 0;
    int stuck = 1;
    int64_t inject_cycle = -1;  // <0: when the program asks for it
    int64_t release_cycle = -1;
    uint64_t max_cycles = 10'000'000;
    std::string obs_out;  // write the per-cycle output hash here
    std::string obs_ref;  // compare the per-cycle output hash against this
    std::vector<uint32_t> monitor_tests;  // the tests a monitor expects, in order
    uint64_t monitor_min = 0;
    uint64_t monitor_max = 0;
    bool quiet = false;
    bool help = false;
};

[[noreturn]] void usage(int rc) {
    std::fputs(
        "usage: Vfaultgrade +program=FILE [options]\n"
        "\n"
        "  --inject-signal NAME   signal to force, as a path below the testbench\n"
        "  --inject-bit N         bit of that signal (default 0)\n"
        "  --inject-type 0|1      stuck-at-0 or stuck-at-1 (default 1)\n"
        "  --inject-cycle N       inject at this cycle; 0 = before the first one.\n"
        "                         Default: when the testbench reports StatusInject\n"
        "  --release-cycle N      release the fault again at this cycle\n"
        "  --max-cycles N         give up after this many cycles (default 10000000)\n"
        "  --obs-out FILE         record the design's outputs, one hash per cycle\n"
        "  --obs-ref FILE         compare the design's outputs against a recording\n"
        "  --monitor-tests A,B,.. judge the run as a monitor outside the design would:\n"
        "                         these tests must be reported, in this order\n"
        "  --monitor-min N        ... each no sooner than N cycles after the one before\n"
        "  --monitor-max N        ... and no later than N cycles after it (0: no bound)\n"
        "  --quiet                do not print the program's character output\n",
        rc ? stderr : stdout);
    std::exit(rc);
}

const char* need_value(int& i, int argc, char** argv) {
    if (i + 1 >= argc) {
        std::fprintf(stderr, "error: %s needs a value\n", argv[i]);
        usage(2);
    }
    return argv[++i];
}

int64_t need_int(int& i, int argc, char** argv) {
    const char* opt = argv[i];
    const char* text = need_value(i, argc, argv);
    char* end = nullptr;
    const long long v = std::strtoll(text, &end, 0);
    if (end == text || *end != '\0') {
        std::fprintf(stderr, "error: %s expects an integer, got '%s'\n", opt, text);
        usage(2);
    }
    return v;
}

Options parse(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--inject-signal") o.signal = need_value(i, argc, argv);
        else if (a == "--inject-bit") o.bit = int(need_int(i, argc, argv));
        else if (a == "--inject-type") o.stuck = int(need_int(i, argc, argv));
        else if (a == "--inject-cycle") o.inject_cycle = need_int(i, argc, argv);
        else if (a == "--release-cycle") o.release_cycle = need_int(i, argc, argv);
        else if (a == "--max-cycles") o.max_cycles = uint64_t(need_int(i, argc, argv));
        else if (a == "--obs-out") o.obs_out = need_value(i, argc, argv);
        else if (a == "--obs-ref") o.obs_ref = need_value(i, argc, argv);
        else if (a == "--monitor-tests") {
            const char* text = need_value(i, argc, argv);
            char* end = nullptr;
            while (*text) {
                o.monitor_tests.push_back(uint32_t(std::strtoul(text, &end, 0)));
                if (end == text || (*end != ',' && *end != '\0')) {
                    std::fprintf(stderr, "error: --monitor-tests expects numbers and commas\n");
                    usage(2);
                }
                text = *end ? end + 1 : end;
            }
        }
        else if (a == "--monitor-min") o.monitor_min = uint64_t(need_int(i, argc, argv));
        else if (a == "--monitor-max") o.monitor_max = uint64_t(need_int(i, argc, argv));
        else if (a == "--quiet") o.quiet = true;
        else if (a == "-h" || a == "--help") o.help = true;
        else if (a[0] != '+') {
            std::fprintf(stderr, "error: unknown option %s\n", a.c_str());
            usage(2);
        }
    }
    return o;
}

// State the testbench's reports share with the main loop.
struct Run {
    uint64_t cycle = 0;
    bool quiet = false;
    bool stop = false;
    bool inject_now = false;
    bool have_value = false;
    uint32_t value = 0;
    uint32_t status = 0;      // as decode_status() read it
    uint32_t status_raw = 0;  // as it was reported
    bool have_status = false;
    uint32_t test_id = 0;
} g_run;

// A monitor outside the design, as a model.
//
// Where the design is a processor that runs its own self-test, the program
// that says whether the tests passed runs on the hardware that has the fault,
// and the fault can break its judgement along with the test. A system can
// leave the judgement to something the fault does not reach: a watchdog or
// monitor that is sent every result and checks it. This is that monitor. It
// sees what any such block would see, the reports, and it takes for a pass
// only this:
//
//   - every test of the list reports once, in the order of the list;
//   - every result is 0;
//   - a report comes no sooner than `min_cycles` and no later than
//     `max_cycles` after the one before, or after reset for the first;
//   - then a pass is reported, no later than `max_cycles` after the
//     last result.
//
// It changes nothing about the run, which ends as the self-test has it end.
// Its verdict is one more field of the END line: `pass`, the first rule that
// was broken, or `nopass` if none was but no pass came either.
struct Monitor {
    std::vector<uint32_t> tests;  // empty: there is no monitor
    uint64_t min_cycles = 0;
    uint64_t max_cycles = 0;  // 0: no upper bound

    size_t count = 0;             // reports accepted
    uint64_t last = 0;            // cycle of the last one
    const char* alarm = nullptr;  // the first rule broken
    bool pass = false;

    bool late(uint64_t cycle) const { return max_cycles && cycle - last > max_cycles; }
    void raise(const char* rule) {
        if (!alarm) alarm = rule;
    }
    // Test `id` returned `value`.
    void report(uint64_t cycle, uint32_t id, uint32_t value) {
        if (late(cycle)) raise("late");
        else if (value != 0) raise("value");
        else if (pass || count >= tests.size() || id != tests[count]) raise("order");
        else if (cycle - last < min_cycles) raise("early");
        else {
            ++count;
            last = cycle;
        }
    }
    // The self-test reported a pass.
    void passed(uint64_t cycle) {
        if (late(cycle)) raise("late");
        else if (count != tests.size()) raise("count");
        else pass = true;
    }
    const char* verdict(uint64_t cycle) {
        if (!pass && late(cycle)) raise("late");
        return alarm ? alarm : pass ? "pass" : "nopass";
    }
} g_monitor;

// FNV-1a over the bytes of one value.
inline void mix(uint64_t& h, uint64_t v, int bytes) {
    for (int i = 0; i < bytes; ++i) {
        h ^= (v >> (8 * i)) & 0xff;
        h *= 0x100000001b3ULL;
    }
}

// One cycle of the design's outputs, folded into one value.
//
// `obs_o` is what the testbench says the world around the design can see. It
// can have any width, and the testbench decides what counts: data that nobody
// reads in a cycle, such as an address without its request, it has to mask.
//
// Comparing this with the fault-free run cycle by cycle is what a lockstep of
// two copies does in hardware, with the recorded run in place of the second.
template <typename T>
uint64_t observe(const T& obs) {
    uint64_t h = 0xcbf29ce484222325ULL;
    mix(h, uint64_t(obs), sizeof(T));
    return h;
}
template <std::size_t N>
uint64_t observe(const VlWide<N>& obs) {
    uint64_t h = 0xcbf29ce484222325ULL;
    for (std::size_t i = 0; i < N; ++i) mix(h, obs[i], 4);
    return h;
}

// An integer property that VPI hands out as a constant object (a range bound).
bool const_of(PLI_INT32 what, vpiHandle obj, int& out) {
    vpiHandle c = vpi_handle(what, obj);
    if (!c) return false;
    s_vpi_value v;
    v.format = vpiIntVal;
    vpi_get_value(c, &v);
    out = v.value.integer;
    return true;
}

// The handle of one bit of a signal, or null (with a message) if the signal
// does not exist, is not forceable, or the bit is out of range.
//
// `bit` counts from 0 at the least significant end of the signal as a flat
// vector. VPI wants an index per packed dimension, as declared, so [35:4],
// [0:31] and [2:0][31:0] need translating: in every dimension the right bound
// is the least significant end.
vpiHandle find_bit(const std::string& signal, int bit, vpiHandle& var, std::string& why) {
    const std::string path = kTop + signal;
    var = vpi_handle_by_name(const_cast<PLI_BYTE8*>(path.c_str()), nullptr);
    if (!var) {
        why = "no such signal, or it is not marked forceable";
        return nullptr;
    }
    int size = vpi_get(vpiSize, var);
    if (bit < 0 || bit >= size) {
        why = "bit out of range (size " + std::to_string(size) + ")";
        return nullptr;
    }
    vpiHandle h = var;
    while (size > 1) {
        int left = 0;
        int right = 0;
        if (!const_of(vpiLeftRange, h, left) || !const_of(vpiRightRange, h, right)) {
            why = "signal has no range";
            return nullptr;
        }
        const int count = (left >= right ? left - right : right - left) + 1;
        const int elem = size / count;  // bits in one element of this dimension
        const int at = bit / elem;
        h = vpi_handle_by_index(h, left >= right ? right + at : right - at);
        if (!h) {
            why = "VPI cannot select the bit";
            return nullptr;
        }
        bit %= elem;
        size = elem;
    }
    return h;
}

// The force-enable mask Verilator keeps next to a forceable signal `x` is the
// variable `x__VforceEn` (for an array element `x[3]`, `x__VforceEn[3]`).
vpiHandle force_enable_of(const std::string& signal) {
    size_t cut = signal.size();
    while (cut > 0 && signal[cut - 1] == ']') cut = signal.rfind('[', cut - 1);
    const std::string path
        = kTop + signal.substr(0, cut) + "__VforceEn" + signal.substr(cut);
    return vpi_handle_by_name(const_cast<PLI_BYTE8*>(path.c_str()), nullptr);
}

// True if exactly bit `bit` of the mask is set, counted flat from the least
// significant end.
bool only_bit_set(vpiHandle mask, int bit) {
    if (!mask) return false;
    s_vpi_value v;
    v.format = vpiVectorVal;
    vpi_get_value(mask, &v);
    if (!v.value.vector) return false;
    const int words = (vpi_get(vpiSize, mask) + 31) / 32;
    for (int w = 0; w < words; ++w) {
        const uint32_t want = w == bit / 32 ? uint32_t{1} << (bit % 32) : 0;
        if (uint32_t(v.value.vector[w].aval) != want) return false;
    }
    return true;
}

// Bit `bit` of a signal's current value, counted flat from the least
// significant end; -1 if it cannot be read.
int read_bit(vpiHandle var, int bit) {
    s_vpi_value v;
    v.format = vpiVectorVal;
    vpi_get_value(var, &v);
    if (!v.value.vector) return -1;
    return (v.value.vector[bit / 32].aval >> (bit % 32)) & 1;
}

bool put(vpiHandle h, int value, PLI_INT32 flag) {
    s_vpi_value v;
    v.format = vpiIntVal;
    v.value.integer = value;
    vpi_put_value(h, &v, nullptr, flag);
    s_vpi_error_info err;
    return vpi_chk_error(&err) == 0;
}

std::vector<uint64_t> read_obs(const std::string& path) {
    std::vector<uint64_t> v;
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) {
        std::fprintf(stderr, "error: cannot read %s\n", path.c_str());
        std::exit(2);
    }
    uint64_t x;
    while (std::fread(&x, sizeof x, 1, f) == 1) v.push_back(x);
    std::fclose(f);
    return v;
}

}  // namespace

// The status that was meant.
//
// It may come from the design that has the fault, and the fault is still
// there when it does: a stuck bit in the register that holds the status word,
// or on the way out, changes one bit of it. The known values differ from one
// another in at least 8 bits, so a word that is one bit away from one of them
// is taken to be that one. Anything else is returned as it is and ends up as
// BADSTATUS.
static uint32_t decode_status(uint32_t word) {
    for (uint32_t code : {kInject, kPass, kFail, kTrap})
        if (__builtin_popcount(word ^ code) <= 1) return code;
    return word;
}

// The reports of the testbench, see faultgrade_pkg.sv.
extern "C" void faultgrade_status(unsigned int word) {
    const uint32_t status = decode_status(word);
    if (status == kInject) {
        g_run.inject_now = true;
        return;
    }
    g_run.status = status;
    g_run.status_raw = word;
    g_run.have_status = true;
    g_run.stop = true;
    if (status == kPass) g_monitor.passed(g_run.cycle);
}

extern "C" void faultgrade_test(unsigned int id) { g_run.test_id = id; }

extern "C" void faultgrade_result(unsigned int value) {
    std::printf("FG TEST cycle=%" PRIu64 " test=%u value=0x%08x\n", g_run.cycle, g_run.test_id,
                value);
    g_monitor.report(g_run.cycle, g_run.test_id, value);
}

extern "C" void faultgrade_value(unsigned int value) {
    g_run.value = value;
    g_run.have_value = true;
}

extern "C" void faultgrade_char(unsigned int code) {
    if (!g_run.quiet) std::fputc(int(code & 0xff), stdout);
}

extern "C" void faultgrade_stop() { g_run.stop = true; }

int main(int argc, char** argv) {
    const Options opt = parse(argc, argv);
    if (opt.help) usage(0);
    g_run.quiet = opt.quiet;
    g_monitor.tests = opt.monitor_tests;
    g_monitor.min_cycles = opt.monitor_min;
    g_monitor.max_cycles = opt.monitor_max;

    const std::unique_ptr<VerilatedContext> ctx{new VerilatedContext};
    // The model has one thread. Left alone, the context starts one more for
    // every core of the machine, and a campaign runs many simulators at once.
    ctx->threads(1);
    ctx->commandArgs(argc, argv);
    const std::unique_ptr<Vfaultgrade> top{new Vfaultgrade{ctx.get(), "TOP"}};

    // Settle the model before anything is forced: the first eval initialises
    // the bookkeeping Verilator uses to notice that a force has changed.
    //
    // The reset starts high and then falls. A flop with an asynchronous reset
    // takes it on that edge. In a design that gates its own clock while it is
    // in reset nothing else would do it: those flops see no clock edge, and
    // would keep the simulator's initial value, 0.
    top->clk_i = 0;
    top->rst_ni = 1;
    top->eval();
    top->rst_ni = 0;
    top->eval();

    const bool want_inject = !opt.signal.empty();
    vpiHandle target = nullptr;
    vpiHandle target_var = nullptr;
    if (want_inject) {
        std::string why;
        target = find_bit(opt.signal, opt.bit, target_var, why);
        if (!target || (opt.stuck != 0 && opt.stuck != 1)) {
            std::printf("FG ABORT cycle=0 signal=%s bit=%d reason=\"%s\"\n", opt.signal.c_str(),
                        opt.bit, target ? "inject-type must be 0 or 1" : why.c_str());
            return 2;
        }
        std::printf("FG ARMED cycle=0 signal=%s bit=%d sa=%d\n", opt.signal.c_str(), opt.bit,
                    opt.stuck);
    }

    std::vector<uint64_t> ref;
    if (!opt.obs_ref.empty()) ref = read_obs(opt.obs_ref);
    FILE* obs_out = nullptr;
    if (!opt.obs_out.empty() && !(obs_out = std::fopen(opt.obs_out.c_str(), "wb"))) {
        std::fprintf(stderr, "error: cannot write %s\n", opt.obs_out.c_str());
        return 2;
    }

    constexpr uint64_t kResetCycles = 4;
    bool injected = false;
    bool released = false;
    uint64_t obs_hash = 0xcbf29ce484222325ULL;
    int64_t diverged_at = -1;
    bool timeout = false;

    const auto t0 = std::chrono::steady_clock::now();
    while (!g_run.stop && !ctx->gotFinish()) {
        if (g_run.cycle >= opt.max_cycles) {
            timeout = true;
            break;
        }
        // Clock low. Inputs and forces change here, between the edges.
        top->clk_i = 0;
        top->rst_ni = g_run.cycle >= kResetCycles;
        top->eval();

        // An explicit --inject-cycle overrides the testbench's request.
        const bool due = opt.inject_cycle >= 0 ? g_run.cycle >= uint64_t(opt.inject_cycle)
                                               : g_run.inject_now;
        if (want_inject && !injected && due) {
            if (!put(target, opt.stuck, vpiForceFlag)) {
                std::printf("FG ABORT cycle=%" PRIu64 " reason=\"vpi force failed\"\n",
                            g_run.cycle);
                return 2;
            }
            top->eval();
            // Exactly this bit must now be forced, and read back at its stuck
            // value; anything else means the wrong thing was forced, or nothing.
            if (!only_bit_set(force_enable_of(opt.signal), opt.bit)
                || read_bit(target_var, opt.bit) != opt.stuck) {
                std::printf("FG ABORT cycle=%" PRIu64 " signal=%s bit=%d "
                            "reason=\"forced bit does not read back\"\n",
                            g_run.cycle, opt.signal.c_str(), opt.bit);
                return 2;
            }
            injected = true;
            std::printf("FG INJECT cycle=%" PRIu64 " signal=%s bit=%d sa=%d\n", g_run.cycle,
                        opt.signal.c_str(), opt.bit, opt.stuck);
        }
        if (injected && !released && opt.release_cycle >= 0
            && g_run.cycle >= uint64_t(opt.release_cycle)) {
            put(target, 0, vpiReleaseFlag);
            top->eval();
            released = true;
            std::printf("FG RELEASE cycle=%" PRIu64 "\n", g_run.cycle);
        }

        // What the design drives during this cycle.
        const uint64_t o = observe(top->obs_o);
        mix(obs_hash, o, 8);
        if (obs_out) std::fwrite(&o, sizeof o, 1, obs_out);
        // The first cycle the outputs are not those of the reference run. A
        // run that goes on after the reference has ended differs from there.
        // One that ends early has no cycle that differs: its length is in
        // the cycle count of the END line.
        if (!ref.empty() && diverged_at < 0
            && (g_run.cycle >= ref.size() || ref[g_run.cycle] != o)) {
            diverged_at = int64_t(g_run.cycle);
        }

        top->clk_i = 1;
        top->eval();
        ++g_run.cycle;
    }
    const double secs
        = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();

    top->final();
    if (obs_out) std::fclose(obs_out);
    if (!g_run.quiet) std::fflush(stdout);

    // BADSTATUS: a status that decode_status() cannot tell from garbage.
    // STOPPED: the simulation was stopped without one.
    const char* result = timeout ? "TIMEOUT"
                         : !g_run.have_status ? "STOPPED"
                         : g_run.status == kPass ? "PASS"
                         : g_run.status == kFail ? "FAIL"
                         : g_run.status == kTrap ? "TRAP"
                         : "BADSTATUS";
    const bool is_bad = std::strcmp(result, "BADSTATUS") == 0;
    std::printf("FG END cycle=%" PRIu64 " result=%s", g_run.cycle, result);
    // The status as it was reported, if that is not exactly what it was read as.
    if (g_run.have_status && (g_run.status_raw != g_run.status || is_bad))
        std::printf(" status=0x%08x", g_run.status_raw);
    // The last test that was reported on: the one that failed, if it stopped there.
    if (g_run.test_id != 0) std::printf(" test=%u", g_run.test_id);
    if (g_run.have_value) std::printf(" value=0x%08x", g_run.value);
    if (!g_monitor.tests.empty()) std::printf(" monitor=%s", g_monitor.verdict(g_run.cycle));
    std::printf(" obs_hash=0x%016" PRIx64, obs_hash);
    if (!ref.empty()) {
        if (diverged_at >= 0) std::printf(" obs=differs obs_first_diff=%" PRId64, diverged_at);
        else std::printf(" obs=same");
    }
    std::printf("\n");
    std::printf("FG PERF cycles=%" PRIu64 " seconds=%.3f khz=%.1f\n", g_run.cycle, secs,
                secs > 0 ? double(g_run.cycle) / secs / 1000.0 : 0.0);
    return 0;
}
