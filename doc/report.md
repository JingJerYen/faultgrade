# Reading the report

**English** | [繁體中文](zh-TW/report.md)

`faultgrade rtl report` prints what a campaign found. This page explains the
tables, what each outcome says about the self-test, and how to dig further. It
is written for a campaign on the RTL. `faultgrade gate report` prints the same
tables for one on the gate netlist, and one more; see
[gate.md](gate.md#the-report).

The example throughout is [ibex-stl](https://github.com/JingJerYen/ibex-stl): a
library of nine tests in software, run by the Ibex core itself, in the core's
configuration `small`. With it come things other designs may not have: a
*program* that judges its own tests, *traps* and their handler. The figures are
here to show how to read a report, not as a result to quote.

## Getting it

```sh
faultgrade rtl report --name stl                     # the tables
faultgrade rtl report --name stl --csv faults.csv    # and one row per fault
```

`stl` is the name of the campaign: the flow and `campaign` name it after the
program's file unless `--name` says otherwise, and `report` takes the program
as well as the name.

Everything the report prints comes from one SQLite file,
`campaign/stl/results.db` in the build directory. The queries further down run
on it directly:

```sh
sqlite3 -header -column build/campaign/stl/results.db
```

| table | holds |
| --- | --- |
| `fault` | one row per fault: `signal`, `bit`, `sa` (0 or 1), `module`; its unit comes from the configuration |
| `result` | what happened to it: `outcome`, `end_result`, `end_cycle`, `value`, `test`, `obs_differs`, `obs_first_diff`, `detail`, and `monitor`, the monitor's verdict |
| `waive` | the faults the analysis found to have no effect, with the `reason` |
| `program` | the fault-free run: its length, the cycle limit, the monitor's window |

## The coverage

```
Campaign stl: 162066 cycles fault-free

Coverage 75.97 %: 28915 of 38061 faults detected (51224 in all, 13163 waived)

unit          faults  waived    kept  detected       %  missed  observed
------------------------------------------------------------------------
fetch           4708     839    3869      2922   75.52     947        99
decode          5282    1145    4137      3657   88.40     480        38
...
top             3938    1348    2590      1039   40.12    1551        59
------------------------------------------------------------------------
total          51224   13163   38061     28915   75.97    9146       294
```

The first line after the length of the fault-free run is the answer. The
coverage is over the faults that are not waived: `faults` is every fault of
the unit, `waived` the ones the analysis showed to have no effect (see
[flow.md](flow.md#faults-without-effect)), `kept` the rest, and `%` is
`detected` of `kept`. That is what the self-test achieves on the logic that is
there: in this configuration a good part of the RTL's signals belong to
features that are switched off. Without a waive list there are no `waived` and
`kept` columns, and the coverage is over every fault.

`missed` is `kept` less `detected`, and `observed` the part of it that made
the outputs of the design differ from the fault-free run: those faults reached
the world around the design, and nothing noticed. A unit is what
`[[faults.unit]]` of the configuration says, as it is when the report is
printed: changing the units needs no new campaign.

## The outcomes

A run ends in one of four ways that count as detected, or it passes.

| column | outcome in the database | decided by |
| --- | --- | --- |
| `sig` | `detected_signature` | the program reported a failure |
| `trap` | `detected_trap` | the testbench reported a trap |
| `hang` | `detected_hang` | no result within the cycle limit |
| `abnormal` | `abnormal_end` | the run ended without a result the testbench can read |
| `observed` | `undetected_observed` | the program reported a pass, and the design's outputs differed from the fault-free run in some cycle |
| `silent` | `undetected_silent` | the program reported a pass, and the design's outputs were the same in every cycle |

The mechanisms are kept apart because they do not rest on the same thing.

**sig** is the self-test's own doing. A test returned something other than a
pass: its signature differed, or the flow counter showed that it did not
run as a whole. A test compares once, when it ends, so a fault that shows early
in a long test is reported late. A few runs in this column reported a failure
for another reason: the fault sent the program down the failure path, or `main`
returned without a result and the start-up code reported for it.

**trap** needs a handler that reports the trap, which the start-up code here
has. The traps that `stl_trap`, `stl_irq` and `stl_decode` raise on purpose go
to handlers of their own and are not counted here; any trap that reaches the
start-up code is taken for a failure. Look at the causes before relying on this
column:

```sql
SELECT value AS mcause, COUNT(*) FROM result
WHERE outcome = 'detected_trap' GROUP BY 1 ORDER BY 2 DESC;
```

Causes 1, 5 and 7 are bus errors. They happen because the fault made the core
access an address outside the testbench's RAM and control block. A system with
more of its address space in use answers fewer stray accesses with an error, so
this part of the column depends on the memory map. Cause 2, an illegal
instruction, is decided inside the core.

**hang** needs a watchdog outside the core. The testbench has none: a run is
cut off at `hang_factor` (2 here) times the length of the fault-free
run. A run that takes longer than normal but ends within the limit is judged
by what it reports.

**abnormal** is a run that ended, but not with a readable result: the status
word the program wrote is none of the known values, or the simulation was
stopped without one. The software that reports the result runs on the core that
has the fault, so the report can be hit as well. It counts as detected on the
assumption that the system takes anything but a correct pass for a failure; see
the
[assumptions](https://github.com/JingJerYen/ibex-stl/blob/main/doc/assumptions.md)
of ibex-stl.

## Noticed, and visible

Two questions can be asked of every run, and the database holds the answer to
both:

- Was the fault **noticed**? That is the outcome.
- Was it **visible**: did an output of the core differ from the fault-free run
  in any cycle? That is `obs_differs`, and `obs_first_diff` is the first cycle
  it did. The outputs are the two bus requests with their address, strobes and
  write data, and the status outputs. The comparison is exact to the cycle.

```sql
SELECT outcome, SUM(obs_differs = 1) AS differs, SUM(obs_differs = 0) AS same
FROM result GROUP BY outcome;
```

| | outputs differ | outputs the same |
| --- | ---: | ---: |
| noticed (`sig`, `trap`, `hang`, `abnormal`) | 28,915 | 0 |
| passed | 294 (`observed`) | 22,015 (`silent`) |

A fault that is noticed is always visible, because the report itself goes
through the outputs: writing a failure instead of a pass, entering the trap
handler and running past the end all change what the core does on the bus. That
leaves three kinds of fault, and each says something different about the
library.

### silent: not exercised

The program ran, reported a pass, and nothing outside the core was different.
Either the program never used the logic the fault is in, or it did and the
effect was lost inside the core, or the fault cannot have an effect at all and
the analysis could not show it.

This is where coverage is gained, as long as the logic is there to be used:
add tests, instructions or operands that use it. What is left after that
belongs to features the configuration switches off, to debug mode, and to
outputs nothing is connected to. Start with where the faults are:

```sql
SELECT f.module, COUNT(*) AS silent
FROM result r JOIN fault f ON f.id = r.fault_id
LEFT JOIN waive w ON w.fault_id = f.id
WHERE r.outcome = 'undetected_silent' AND w.fault_id IS NULL
GROUP BY f.module ORDER BY silent DESC;
```

A fault is silent with respect to the program that was run, no more. It says
nothing about whether the fault is harmless in an application.

### observed: exercised, but not checked

The fault changed what the core does on its outputs, and the program still
reported a pass. These are the faults to look at first: the effect is known to
leave the core, and nothing caught it.

```sql
SELECT f.signal, f.bit, f.sa, r.end_cycle, r.obs_first_diff
FROM result r JOIN fault f ON f.id = r.fault_id
WHERE r.outcome = 'undetected_observed' ORDER BY f.signal, f.bit;
```

Compare `end_cycle` with the length of the fault-free run (the first line of
the report):

- **Same length.** A result went wrong, or arrived in another cycle, and was
  not folded into a signature. The fix is in the test: fold in more of what it
  computes. These are cheaper to gain than silent faults, since the logic is
  already exercised. Some cannot be gained by software at all: an alert output
  stuck at 1 is visible to the system, and to no instruction.
- **Another length.** The fault changed the way through the program: a test was
  left out, or the branch to the failure path was not taken, and a pass was
  reported early. Software running on the faulty core cannot rule this out; it
  is what a watchdog outside the design is for.

### noticed: how late?

Coverage does not say when a fault was noticed. `obs_first_diff` does: it is
the first cycle the core put something wrong on its outputs, and `end_cycle` is
when the run ended.

```sql
SELECT outcome,
       SUM(end_cycle - obs_first_diff <= 20)               AS at_the_report,
       SUM(end_cycle - obs_first_diff BETWEEN 21 AND 1000) AS within_1000,
       SUM(end_cycle - obs_first_diff > 1000)              AS later
FROM result
WHERE outcome IN ('detected_signature', 'detected_trap', 'abnormal_end')
GROUP BY outcome;
```

| | at the report | within 1,000 cycles | later |
| --- | ---: | ---: | ---: |
| `sig` | 14,488 | 511 | 4,911 |
| `trap` | 1,312 | 1,017 | 1,017 |
| `abnormal` | 262 | 176 | 152 |

In the first column the only thing that differed was the report: the fault was
caught before it showed anywhere else. In the last, the core had been putting
out something wrong for more than 1,000 cycles. For `sig` that is mostly the
price of comparing a signature once, at the end of a test.

## Judged by a monitor

Everything above is the run as the program judged it. The simulator judges
every run a second time, as a monitor outside the core would that is sent each
test's result: see [testbench.md](testbench.md#the-monitor) for its rules. The
report says in a line what it makes of the same runs:

```
Monitor:      detects 65 more: 22 count, 33 value, 7 early, 3 late
                count: the program reported a pass before every test had reported
                value: a test's result was not 0, and the program passed all the same
                early: a report sooner than the window allows
                late: a report, or the pass, later than the window allows
                window: 282 to 91098 cycles from one report to the next
```

or, when it detects nothing the program does not, `detects the same 28915
faults`. The program's pass is one of the things the monitor asks for, so it
detects all the program does; a fault it lets through that the program
detects is an error the report names.

The faults only the monitor detects are those that broke the judge along with
the judged. They are among the `observed` ones: the outputs of the core
differed, and the program reported a pass.

- **count**: the program left its loop after the first test, or before it,
  and reported a pass some 3,080 cycles into a run of 162,066.
- **value**: a result other than 0 was reported, and the program passed all
  the same. Either the comparison of the result went wrong along with the
  test: with one bit of the ALU's operation stuck, all nine tests reported a
  failure and the program still reported a pass. Or no jump was taken any
  more, and the program fell through the calls and the comparisons to the
  place where it reports a pass, some hundred cycles after the start.
- **early**: the reports came in a burst, nine within some two hundred cycles,
  or the first one came too soon.
- **late**: every result was right, and the run took more than half as long
  again.

`result.monitor` has the verdict for every fault:

```sql
SELECT monitor, COUNT(*) FROM result GROUP BY 1 ORDER BY 2 DESC;
```

`nopass` is a run in which no rule was broken and no pass came: the program
reported a trap or nothing at all.

The window is the part to look at: a monitor with a wider one than the
campaign's catches fewer of the `early` and `late` faults.

## The lines below the table

```
Detected by:  signature 19910, trap 3346, hang 5069, abnormal end 590
```

How the detected faults were detected; a way that detected none is left out.
They are not worth the same: a signature mismatch is the self-test's own
doing, a trap needs a handler that reports it, a hang a watchdog outside the
design, and an abnormal end counts on the system taking anything but a correct
pass, in time, for a failure. `--csv` has the outcome of every fault, and
[The outcomes](#the-outcomes) says what each one means.

```
Tests:        1: 7082   2: 650   3: 3995   4: 7833   5: 2139   6: 843   7: 276
              8: 38   9: 75   other: 5984
```

The detected faults by the test that was running. The program tells the
testbench which test it is about to run, and it stops at the first one that
does not pass, so a fault is counted under the first test that catches it: a
test that runs late gets what the ones before it left. `other` is a run in
which no test had been announced yet, or in which the fault changed the
number on its way out. Most hangs are there: the core stopped working as soon
as the fault was injected, and no test can take the credit.

A test is shown by its number, unless [`tests`](config.md#names-for-the-tests) in
the configuration gives it a name. Tests that belong together there are added up
here; `--csv` has each by its own name.

```
Status words: 961 read with one wrong bit: 486 FAIL, 475 TRAP
```

The status values differ from one another in at least 8 bits, and the
testbench takes a word that is one bit away from a value to be that value.
This line says how often that happened. The word as written is in
`result.detail`.

```
Waived:       11359 CONST0, 127 CONST1, 1677 UNOBSERVABLE; all 13163 passed silently, as the analysis says
```

Waived faults are injected like any other. Each must come out `silent`; one
that does not contradicts the analysis, is listed as an error, and makes the
report exit with a failure.

```
Missed and observed: these reached the outputs of the design undetected
  u_core.u_top.instr_addr_o[0] SA1  top         from cycle 75
  ...
  ... and 284 more: `faultgrade rtl report --csv faults.csv` lists every fault
```

The first ten of the `observed` faults, with the cycle in which the outputs
first differed: the ones to look at first when the self-test is to be made
better. A signal of one bit is named without an index.

## An incomplete campaign

A fault can be left without a result: the campaign was interrupted or limited
to some groups, a simulator did not behave like the fault-free one and was not
used, a run ended in a simulation error, or the fault could not be injected.

Such a fault stays in the denominator and counts as not detected. A campaign
that went wrong in part can then only understate the coverage, never overstate
it. The report says so before the coverage, adds a `no result` column, and
exits with a failure:

```
WARNING: 1316 faults have no result (1316 not run). They count as not
detected: the coverage below is a lower bound.
```

Run `faultgrade rtl` again; it builds what is missing, and only the faults
without a result are run.

## Looking at one fault

Every fault can be run again by hand. Take the simulator from the `group`
column of `faultgrade rtl report --csv`, which is where the signal is in the fault
list as it is cut now, and give it the fault:

```sh
build/sim/c36/Vfaultgrade +program=stl.vmem --quiet \
    --obs-ref build/campaign/stl/golden.obs \
    --inject-signal 'u_core.u_top.gen_regfile_ff.register_file_i.g_plain_rf.g_rf_flops[15].rf_reg_q' \
    --inject-bit 0 --inject-type 0
```

```
FG INJECT cycle=74 signal=... bit=0 sa=0
FG TEST cycle=3072 test=1 value=0xa24fcfec
FG END cycle=3084 result=FAIL test=1 value=0xa24fcfec obs_hash=... obs=differs obs_first_diff=3072
```

`FG TEST` is what a test returned: 0 for a pass, otherwise what differed. All
lines are explained in [testbench.md](testbench.md#what-a-run-prints).

## What the figures do not say

- They are for RTL signals, not for the gates of a netlist. The gate-level flow
  has figures of its own for the same program, and they are higher; why the
  two differ is in [gate.md](gate.md#which-figure-to-take).
- `trap` depends on the memory map, `hang` and `abnormal` on a watchdog outside
  the core. Only `sig` is the self-test alone.
- The monitor's figures are those of a model without faults of its own, and
  with the window the campaign gave it.
- A fault counted as detected may have been visible for a long time before; see
  above.
- The analysis that waives faults is conservative, so faults without effect
  remain among the silent ones.
