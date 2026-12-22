# The testbench

**English** | [繁體中文](zh-TW/testbench.md)

A testbench puts the design into a world it can run in, runs the self-test, and
reports. Everything else is done by the main program every simulator has,
`faultgrade/sim/driver.cpp`: clock and reset, the fault, the comparison with
the fault-free run. No C++ is written for a project.

![What the driver does and what the testbench does](img/simulator.svg)

The driver gives the testbench its clock and reset, and forces the fault
straight into the design through VPI. The testbench gives back `obs_o` every
cycle and reports how the self-test goes by calling the functions of
`faultgrade_pkg`. The driver prints all of it as `FG` lines, which the campaign
reads.

[example/tb/tb.sv](../example/tb/tb.sv) is a complete one. `faultgrade init`
writes one to start from, with everything below but the self-test: every
input of the design driven with 0, every output in `obs_o`, a pass 100 cycles
after reset.

## The ports

```systemverilog
module tb
  import faultgrade_pkg::*;
(
  input  logic         clk_i,
  input  logic         rst_ni,
  output logic [N-1:0] obs_o
);
```

The module can have any name; the ports cannot, and there are no others.

**`clk_i`, `rst_ni`.** The reset is active low and lasts four clock cycles. It
starts high and then falls, so a flop with an asynchronous reset gets its edge
even in a design that gates its own clock while in reset.

**`obs_o`** has everything the world around the design can see of it, at any
width. Once a cycle, before the rising edge, it is compared with the
fault-free run. That tells whether a fault reached the boundary of the design,
whatever the self-test concluded. It is the comparison a lockstep of two copies
makes in hardware.

What nobody reads in a cycle has to be masked: an address without its request,
data without its valid. Otherwise a difference that nobody can see counts as
one that somebody can.

## The design under test

The testbench has one instance of the design's module, and the gate-level flow
puts the netlist in its place. Therefore

- the instance sets no parameters. The netlist is made with the defaults. A
  small module around the design is the place for them;
- nothing in the testbench refers to a signal inside the instance;
- the testbench's files stand alone. Packages it shares with the design have
  to be in `testbench` as well as in the design's files.

That module is also the place to tie off inputs that never change. The analysis
of faults without effect takes it for the whole world: an input tied there is a
constant, one that is a port can do anything, and only what is an output can
be seen.

## The reports

`faultgrade_pkg` is compiled with every testbench. Its functions are called
from a clocked block, at the rising edge of `clk_i`:

| function | |
| --- | --- |
| `faultgrade_status(word)` | one of the values below |
| `faultgrade_test(id)` | the test the next result belongs to: a number of its own, not 0 |
| `faultgrade_result(value)` | the result of that test, 0 for a pass |
| `faultgrade_value(value)` | a word to keep with the outcome: a signature, the cause of a trap |
| `faultgrade_char(code)` | a character of the program's output |
| `faultgrade_stop()` | ends the run, without a result if there was no status |

| status | |
| --- | --- |
| `StatusInject` | the fault may be injected from here on |
| `StatusPass` | the self-test passed; ends the run |
| `StatusFail` | it found something; ends the run |
| `StatusTrap` | the design raised an error itself, such as an unexpected trap; ends the run |

In every cycle the driver first changes what changes between the edges, with
the clock low, and then raises it:

![One clock cycle](img/cycle.svg)

A report made at a rising edge therefore takes effect in the cycle after: the
fault goes in one cycle after `StatusInject`, and the cycle of a pass or a
failure is the last one of the run.

A run needs `StatusInject` and one of the others. The tests and their results
are optional; without them there is no table by test, and no
[monitor](#the-monitor).

The statuses are ASCII words, any two of which differ in at least 8 bits. When
the design is a processor that runs its own self-test, the word comes from the
hardware with the fault in it, and a stuck bit in the register that holds it,
or on the way out, changes one bit. A word that is one bit away from a value is
therefore taken to be that value. Any other word ends the run as `BADSTATUS`.
Software can use the values as they are in
[faultgrade_pkg.sv](../faultgrade/sim/faultgrade_pkg.sv).

## The program

`faultgrade rtl <program>` gives the testbench the file as
`+program=<file>`. What is in it is the testbench's business: a memory image, a
list of patterns, a seed. The campaign only keeps its hash.

A testbench that has its test in itself needs no program. Given none, and none
listed in the configuration, `faultgrade rtl` runs it without `+program=`, in a
campaign called `selftest`.

```systemverilog
initial begin
  string file;
  if ($value$plusargs("program=%s", file)) $readmemh(file, mem);
end
```

## What a run prints

A simulator is a program of its own, and can be started by hand:
`build/sim/golden/Vfaultgrade +program=<file>`; `--help` lists its options.
Every line about the run starts with `FG`, an event and `key=value` fields:

```
FG ARMED cycle=0 signal=u_dut.u_calc.u_mul.count_q bit=2 sa=1
FG INJECT cycle=5 signal=u_dut.u_calc.u_mul.count_q bit=2 sa=1
FG TEST cycle=38 test=1 value=0x00000000
FG TEST cycle=140 test=2 value=0x00000000
FG TEST cycle=193 test=3 value=0x01008006
FG END cycle=194 result=FAIL test=3 value=0xfac2f27d monitor=value obs_hash=0xa882696e7ca1c371 obs=differs obs_first_diff=155
```

`result` is `PASS`, `FAIL`, `TRAP`, `TIMEOUT` (the cycle limit was reached),
`BADSTATUS`, or `STOPPED` (the run ended without a status).

The same run, cycle by cycle:

![The run above on a time line](img/run.svg)

## The monitor

`result` is what the self-test says. Where that is software on the design
itself, a fault that breaks a test can break the comparison of its result as
well, or send the program past the tests to the place where it reports a pass.

A system can leave the judgement to something the fault does not reach: a
watchdog or monitor that is sent every result and checks it. The simulator has
a model of one. It asks nothing of the testbench: it watches the reports that
are made anyway, and takes for a pass only this:

- every test of its list reports once, in the order of the list;
- every result is 0;
- a report comes no sooner than its lower bound and no later than its upper
  bound after the one before, or after reset for the first;
- then a pass is reported, no later than the upper bound after the last
  result.

The run itself is not changed and ends as the self-test has it end. The
monitor's verdict is one more field of the `END` line:

| `monitor=` | |
| --- | --- |
| `pass` | all of the above |
| `value` | a result that was not 0 |
| `order` | a test out of turn, twice, or one too many |
| `count` | a pass before every test had reported |
| `early`, `late` | a report, or the pass, outside the window |
| `nopass` | no rule broken, but no pass either: a failure or a trap was reported, or nothing |

The list and the window are options of the simulator (`--monitor-tests`,
`--monitor-min`, `--monitor-max`). A campaign sets them from the fault-free
run, see [flow.md](flow.md#a-campaign).
