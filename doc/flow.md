# The RTL flow

**English** | [繁體中文](zh-TW/flow.md)

How a campaign is put together: the fault list, the simulators, the runs, and
the analysis that takes out faults without effect. What the project brings
along is in [testbench.md](testbench.md), how to read the result in
[report.md](report.md).

| step | command | does | writes to the build directory |
| --- | --- | --- | --- |
| fault list | `faultgrade rtl faults` | lists the fault sites, cuts them into groups | `faults/` |
| analysis | `faultgrade rtl waive` | finds the faults without effect (optional) | `faults/waive.csv`, `analysis/` |
| simulators | `faultgrade rtl build` | one fault-free, one per group | `sim/` |
| campaign | `faultgrade rtl campaign` | one run per fault | `campaign/<name>/results.db` |
| report | `faultgrade rtl report` | the tables | |

`faultgrade rtl <program>` does them all, each only if it has to; see
[All steps at once](#all-steps-at-once). `faultgrade init` writes the
configuration and a testbench to start from; see the
[README](../README.md#a-project-of-your-own). `faultgrade/` is the code, one
module per step.

This is the flow at RTL level: a fault site is a bit of a signal. The same
campaign on a gate netlist, where a fault site is a pin of a cell, is a flow
of its own; see [gate.md](gate.md).

Figures used as examples here are from
[ibex-stl](https://github.com/JingJerYen/ibex-stl), the software test library
for the Ibex RISC-V core, with the core's configuration `small`.

## The fault list

A fault is one bit of one RTL signal held at 0 or 1, from the moment the
testbench reports `StatusInject` until the end of the run.

`faultgrade rtl faults` elaborates the design with pyslang and lists every net and
variable below the instance `scope`, with every element of an
unpacked array as a signal of its own. A signal of width w stands for 2w
faults. Generate branches the configuration does not select contribute nothing.

Signals matching `exclude` are left out, and each fault is put under the first
`[[faults.unit]]` whose prefix matches its path: the unit it is reported under.
A list of your own, `list` in `[faults]`, chooses the faults that count; see
[fault-list.md](fault-list.md).

## The simulators

A signal can only be forced if Verilator was told so when the model was built,
with `forceable` in a `.vlt` file, and every such signal makes the model
slower: with all of them forceable the model is about a thousand times slower
than with none. The signals are therefore cut into groups of `group_signals`
(50) variables, and each group becomes a simulator of its own. A module's
variable is forceable in all instances of the module or in none, so the
instances stay together; an array counts once.

Everything that is not forceable is left to Verilator's optimiser, which may
merge it with what drives it. A force still reaches only the readers of the
forced signal: [forceable.md](forceable.md) shows why, on a toy design.

`faultgrade rtl build` builds them all, and a fault-free one called `golden`. A
simulator whose sources and options have not changed is left as it is.

## A campaign

`faultgrade rtl campaign <program>` does three things, then classifies each run
and stores the result.

![A campaign](img/campaign.svg)

1. **The fault-free run.** The program is run on `golden`. It has to pass. Its
   length sets the cycle limit for the faulty runs, `hang_factor` times as
   long, and the hashes of its outputs are kept as the reference. The tests it
   reports, in their order, are what the monitor expects of every other run,
   and the monitor's window is `monitor_window` applied to the
   shortest and the longest time between two of its reports: half the
   shortest to one and a half times the longest.
2. **A check of every simulator.** Each group's simulator runs the program
   without a fault and must behave exactly like `golden`: same result, same
   length, same outputs in every cycle, and a pass from the monitor. One that
   does not is not used: its faults get no result, the campaign fails, and the
   report counts them as not detected.
3. **One run per fault**, on the simulator of its group. The fault is forced
   through VPI and read back to make sure it took.

Results go into the database as they come in. A campaign that was interrupted
continues where it stopped; `--fresh` starts over. The database keeps what its
results were got with: the program, the fault list, and a digest of the files
the simulators were built from. If one of them has changed since, the campaign
refuses to add to it and asks for `--fresh`; within `faultgrade rtl` the old
results are discarded instead. Which group a fault is simulated in is not kept:
it is looked up when the fault is run, so the list can be cut again without
losing a result. `--group` and `--limit` limit a run to some groups or to a
number of faults per group, for a quick look.

How a run is classified is in [report.md](report.md#the-outcomes).

## All steps at once

`faultgrade rtl <program>` goes through the steps in order and prints a line
for each. `faultgrade.log` in the build directory has the same lines, the
command and when it was given, and under the line of a step what it printed
besides, such as the fault list by unit. Without a program it takes those
listed as `programs` in `[campaign]` of the configuration, and has a campaign
and a coverage step for each. If the configuration lists none, the testbench is
run without a program, in a campaign called `selftest`.

```
1. Fault list .......................... 880 faults, 4 groups; up to date
2. Waive analysis ...................... 32 faults without effect; up to date
3. Simulators .......................... 1 golden, 4 fault simulators; up to date
4. Campaign selftest ................... build/selftest.hex
   4.1 Golden run ...................... PASS in 219 cycles; hang limit 1438 cycles
   4.2 Fault-free check ................ 4 of 4 fault simulators identical to the golden run
   4.3 Fault runs ...................... 880 of 880 faults to run, 16 jobs
5. Coverage selftest ................... detected 835 of 880 faults (94.89 %); ...
```

A step is done again only if its result is not current. The fault list and the
analysis keep, in `stamps/`, a digest of what they were made from: the source
files and those in the directories of included files, the macros, the fields of
the configuration they use. Which tools are used is left out, since that
depends on the environment: after changing to another Yosys, run `faultgrade
rtl waive` and `faultgrade gate netlist` again by hand. A simulator is current
when nothing Verilator read for it is newer than it and its command line is the
same. A campaign continues unless its results were got with something else, as
above. A fault list made again from changed sources that comes out the same
leaves the files as they were, so no simulator is built again for it.

`faultgrade status` makes the same checks and changes nothing: it shows for
each step of both flows whether it is current, for each campaign how many
faults have a result and whether they are still current, and the command to
go on with.

Without Yosys the analysis is skipped, and a waive list that is not current is
removed rather than used. Each step can still be run on its own; it then says
when a step it rests on is not current, and goes on.

## Faults without effect

Many faults cannot be detected by any test, because they change nothing that
leaves the design: the logic of a feature the configuration switches off, a
bit that never changes held at the value it has anyway. Counting them as
undetected says nothing about the self-test.

`faultgrade rtl waive` finds such faults without simulation. It synthesises the
module named in `module` to a gate netlist with Yosys and gives a fault one of
these reasons, or none:

| reason | meaning |
| --- | --- |
| `CONST0`, `CONST1` | the bit always has this value, so holding it there changes nothing |
| `UNOBSERVABLE` | nothing the bit can change ever reaches an output of that module |

- A bit is constant if it comes out as 0 or 1 whatever the inputs of the module
  do. For flops this is an induction over the reset values: assume the flops
  keep them, and drop each one that can get another value.
- A bit is observable if the difference a fault on it makes can get to an
  output. A walk follows the difference forward from the fault. It cannot
  pass where the other inputs of a gate fix the output, such as the input a
  multiplexer with a constant select does not take.

`faultgrade/waive.py` describes both in full. The analysis only waives what
it can show; in doubt a fault is kept.

The netlist has to do what the simulator does, with a fault in it as well.
Therefore Yosys gets a copy of the sources without the words `unique` and
`priority`. `unique case` promises that no two branches apply at once, and
Yosys makes use of that: a branch that does the same as the default is left
out. With a stuck select signal two branches can apply. The simulator then
takes the first one, the netlist would take the other, and the fault would be
found to have no effect although it has one.

Waiving changes the report and nothing else. The waived faults are injected
like any other, as a check on the analysis: each must pass with no output of
the design differing in any cycle. One that does anything else is reported as an
error.

### States that are never reached

Computed one bit at a time, the induction does not see that a state machine
never enters some of its states. For Ibex it did not see that the core never
enters debug mode, although the debug request is tied to 0. For that the
same induction is done with a SAT solver (`faultgrade/prove.py`), which
reasons about all bits together:

1. **Flops.** Every flop with a constant reset value is a candidate; nobody
   lists them. The solver is given one cycle of the design in which the
   candidates have their reset values and every other flop and every input
   is free, and is asked whether a candidate can get another value. Those
   that can are dropped and the question is asked again, until the answer is
   no. What is left keeps its reset value for ever.
2. **Gates.** With those flops at their values, the solver is asked, gate by
   gate, whether any value of the other flops and of the inputs gives the
   gate another output than the one it has in a random simulation.

For Ibex it finds that `debug_mode_q` stays 0, that `dcsr`, `depc` and
the two `dscratch` registers keep their reset values, that the controller is
never in a debug state, and from those the nets that only matter in debug
mode: the write enables of the debug registers, the request to enter debug
mode. It also finds what has nothing to do with debug, such as the error
flops of features the configuration leaves out. `analysis/proved.txt` lists
every bit, `proof.log` says how the proof went. The solver is `yices-sat`,
which comes with Yosys in the OSS CAD Suite; `$SAT_SOLVER` names another that
takes a DIMACS file and prints a model.

The proved constants are used like the others. What makes this safe is the
walk, which lets a constant stop a difference only as long as the difference
has not reached that constant itself:

- A fault that breaks what a constant rests on reaches the constant, and from
  then on the constant stops nothing. `debug_mode_q` stuck at 1, or a fault
  that lets an instruction write `dcsr`, is kept.
- A constant held at its other value is a fault like any other. It is waived
  only if the walk shows that nothing reads the bit.

What it does not find:

- **Only bits that keep one value.** A fact about several bits that change,
  such as two states never being active together, is not looked for, and a
  flop that is constant because of such a fact is not found.
- **One cycle from any state.** The other flops are free, so the solver also
  answers with states the design never gets to. A flop that could only leave
  its value from such a state is dropped.
- **A changed value that nothing uses.** A bit of `depc` stuck at the value
  it does not have is a difference in `depc`. That no instruction can read it
  outside debug mode is a property of the two designs side by side, which a
  walk along the wires does not see. These faults stay in the list as faults
  no program detects.
- **It takes time**: for Ibex about a minute and a half, most of it the
  questions about the gates, and six to eight minutes in a configuration with a
  single-cycle multiplier.

Nothing is taken out by hand: what is waived is what the tools show again in
every run.

Two limits are worth knowing:

- **The analysis is conservative**, so faults without effect remain among the
  undetected ones. In particular it cannot judge a bit that the netlist ties
  straight to a constant when that bit is held at the other value.
- **It has a blind spot.** A procedural block that calls a function which reads
  a variable of the module is not seen as reading that variable; see `readback`
  in `faultgrade/enumerate.py`. Injecting the waived faults all the same is
  what guards this case.
