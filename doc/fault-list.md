# A fault list of your own

**English** | [繁體中文](zh-TW/fault-list.md)

By default every bit of every signal below `scope` is in the fault list,
less those matching `exclude`. A list of your own says which faults count
instead: the faults of one part of the design, those a safety analysis found
to matter, or those a campaign missed, to try another program on. Only those
are simulated, and the coverage is over those.

```toml
[faults]
list = "safety-faults.csv"
```

The list is of RTL faults; the gate-level flow takes the cells that make
the signals of the list ([In the gate-level flow](#in-the-gate-level-flow)).

## The file

A CSV file with a header line. `signal` is needed; `bit` and `sa` are
optional, and any other column is ignored, so that the CSV of a report can be
given as it is, or with the rows that are not wanted taken out.

```csv
signal,bit,sa
u_dut.u_calc.mul_busy_q,,
u_dut.u_calc.regs_q[3],7,1
u_dut.u_calc.u_alu.*,,
```

| column | |
| --- | --- |
| `signal` | the path below the testbench, as in the report: `u_dut.u_calc.regs_q[3]` for an element of an array. `*` and `?` match any characters and one character; brackets are an index, not a pattern |
| `bit` | one bit of the signal; empty for every bit |
| `sa` | `0` or `1`; empty for both |

A row whose signal is an instance followed by `.*`, `u_dut.u_calc.u_alu.*`,
is the instance: every signal below it, and in the gate-level flow every cell
below it.

Lines starting with `#` are comments. A fault in more than one row counts
once.

Every row has to match at least one fault of the whole list, the one there
would be without `list`. A row that matches nothing is an error, which says
which row and why: no such signal, no such bit, or a signal left out by
`exclude` or one that cannot be forced. Nothing is left out quietly.

## The steps

| step | with a list |
| --- | --- |
| fault list | lists every signal as before, checks the list against them, and cuts only the signals of the list into groups. `141 of 880 faults, in safety-faults.csv; 1 group` |
| analysis | optional, as before. It looks only at the faults of the list: whether any of those have no effect |
| simulators | one per group: only those with signals of the list |
| campaign | runs the faults of the list |
| report | the coverage over the faults of the list; the first line names the list: `Fault list: safety-faults.csv, 138 of 880 faults` |

A group holds whole variables, as before: with one bit of a signal in the
list, the simulator can force every bit of it, and only that one is run.

The list is an input of the fault list like the sources: a change of its
contents makes the fault list not current, and the flow makes it again, and
runs again the campaigns made from the old one.

The analysis and the list answer different questions: the list says which
faults count, the analysis which of them cannot have an effect. With both,
the coverage is over the faults of the list that are not waived.

## In the gate-level flow

The netlist is made of the whole design, as before. Its fault list is made
from the RTL list: for each bit of each signal of the list, the pins of the
cells that make it. The `sa` column has no meaning there, since a stuck-at at
a pin does not keep its value through the cells, and both faults of every pin
are taken.

A signal keeps its name in the netlist when it is a port, a register, or a
wire Yosys did not merge away; in the example, 45 of the 48 signals do. For
such a bit, the cells that make it are found by going back from its net,
through the cells that drive it, until nets that have a name of their own:
ports, registers, other signals. Through a flop the way goes on at its data
and enable inputs; clock, reset and set are not followed. Example, `mul_busy_q` of the
example's `calc.sv`:

```systemverilog
assign mul_start  = cmd_valid_i & mul & ~mul_busy_q;   // mul: cmd_i[30:28] decoded
mul_busy_q <= mul_start | (mul_busy_q & ~mul_done);
```

```
 cmd_i[30] ─┐
 cmd_i[29] ─┴ U4 AND ─┐
 cmd_i[28] ────────── U8 ANDNOT ─┐
 cmd_valid_i ─────────────────── U167 AND ─┐
 mul_done ── U0 NOT ──────────────────────── U196 MUX ── D ┤U274 DFF├ Q ══ mul_busy_q ══╦═► U168.B
                                               ▲ S                                     ╚═► U196.S
                                               └──────────── mul_busy_q ───────────────┘
```

The six cells U274, U196, U0, U167, U8 and U4, with their 19 pins, are what
makes `mul_busy_q`: a fault at any of them can make it wrong. `mul` has no net
of its own, but its cells, U4 and U8, are among them. The way back stops at
`cmd_i`, `cmd_valid_i` and `mul_done`, which have their own names.

A cell can make more than one signal of the list; it is taken once. The cells
of one bit can be many: bit 0 of the ALU's result depends on every bit of
both operands through the saturation, and makes 89 cells, most of the ALU.
`build/gate/faults/from-list.csv` has the cells and pins of each bit, and
`faultgrade gate faults` names the bits with the most, here for the rows
`mul_busy_q`, `mul`, bit 0 of the ALU's `result_o`, bit 7 of `regs_q[3]`
and the instance `u_mul`:

```
safety-faults.csv: 4 signals, 3 of them in the netlist and 1 instance; 318 of the 930 cells
  not in the netlist: u_dut.u_calc.mul
  most cells: u_dut.u_calc.u_alu.result_o[0] 89, u_dut.u_calc.regs_q[3][7] 7, u_dut.u_calc.mul_busy_q[0] 6
  the cells of each bit: build/gate/faults/from-list.csv
```

A signal of the list without a net of its own name gives no faults: it is
named, as above, and that is all; nothing is looked for in its place.

A row that names an instance takes every cell below the instance, and only
those: the logic that makes the instance's inputs is outside it, and is not
taken.

A list of pins of the netlist is not taken. The netlist is faultgrade's own,
of the generic gates of Yosys, with names such as `U274`: a list made by
another tool on another netlist, one of a cell library, would not match it.

## The FMEDA workbook

Made as before, over the faults there are. Its fault model says where they
come from: `SA0 and SA1 on every pin of the cells that make the signals of
safety-faults.csv`.

## Not done

- A list of pins of the netlist, as above.
- The classification of another tool, such as faults it found safe, taken as
  waived.
