# faultgrade

**English** | [繁體中文](README.zh-TW.md)

<img src="doc/img/logo.svg" alt="" width="96" align="right">

Measures how many stuck-at faults a self-test detects. Every fault is injected
in simulation, one at a time, and the outcome recorded; the report says what
share was noticed, by which mechanism, and which part of the design the rest
is in. There are two fault lists, each with a flow of its own:

- **RTL**: every bit of every signal of the design, stuck at 0 and at 1 (SA0,
  SA1). Fast, and close to the source.
- **Gates**: every pin of every cell of a netlist that Yosys makes of the
  design. Closer to the hardware, with coverage for each block, and from there
  a workbook to support a failure-mode analysis (FMEDA) after ISO 26262-5.

It is all open source: simulation with [Verilator](https://verilator.org), and
synthesis with [Yosys](https://github.com/YosysHQ/yosys).

The design can be anything synthesisable in SystemVerilog, and the self-test
anything a testbench can run: a program on a processor core, or patterns that
the testbench applies. What faultgrade needs from a project is

- a testbench with three ports, which reports through a few functions
  ([doc/testbench.md](doc/testbench.md)), and
- a configuration file ([doc/config.md](doc/config.md)).

[ibex-stl](https://github.com/JingJerYen/ibex-stl), a software test library
for the Ibex RISC-V core, is measured with it.

## What you need

- [Verilator](https://verilator.org) 5.052 or later, and the C++ compiler it
  uses
- Python 3.11 or later with [pyslang](https://pypi.org/project/pyslang/)
- For the analysis of faults without effect and for the gate-level flow: Yosys
  with the [slang frontend](https://github.com/povik/yosys-slang), and the SAT
  solver `yices-sat`. All come with the
  [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build).
- For the FMEDA workbook only: the Python package
  [openpyxl](https://pypi.org/project/openpyxl/)

`VERILATOR`, `YOSYS` and `SAT_SOLVER` in the environment name the tools, if
they are not on the `PATH`. The solver is looked for next to Yosys as well.
[docker/Dockerfile](docker/Dockerfile) has all of them.

```sh
git clone https://github.com/JingJerYen/faultgrade.git
cd faultgrade
pip install .                   # or: uv tool install .
faultgrade tools                # what is found, and whether it will do
```

Either gives the command `faultgrade` that the rest of this page uses;
`'.[fmeda]'` in place of `.` brings openpyxl as well. It also runs from the
checkout without being installed: `python3 -m faultgrade`, with the checkout's
directory on `PYTHONPATH`. A project can have it as a git submodule, as
ibex-stl does.

## The example

[example/](example/) is a small calculator with four registers and a serial
multiplier, and a self-test of three parts that its testbench runs. There is no
processor in it. Both flows take seconds:

```sh
make -C example rtl                   # 880 faults
make -C example gate YOSYS=<path>     # 6,478 faults
```

## A project of your own

`faultgrade.toml` and a testbench are all it takes, and `faultgrade init`
writes both for a design:

```sh
faultgrade init --top <module of the design> <its files>   # or -f <file list>
faultgrade rtl
```

The testbench it writes drives every input with 0, compares every output with
the fault-free run, and passes 100 cycles after reset: the whole flow runs at
once, with a coverage of about 0. The self-test is what then takes the place of
that part; [doc/testbench.md](doc/testbench.md) says what a testbench needs,
and [example/tb/tb.sv](example/tb/tb.sv) is a complete one.

`init` finds the clock and the reset by their names (`--clock`, `--reset`
otherwise; `--reset none` for a design without one), and makes a unit of each
instance at the first level below the top that has more than one. A design
with an interface or an inout port needs a module around it with plain ports.

## The steps

![The steps of the two flows](doc/img/overview.svg)

In the directory of the project's `faultgrade.toml`:

```sh
faultgrade rtl <program>              # every step of the RTL flow, and the coverage
faultgrade gate <program>             # every step of the gate-level flow, and the FMEDA workbook
faultgrade rtl report <program>       # the full report; gate report for the gate-level one
```

With the programs listed as `programs` in `[campaign]` of the configuration,
`faultgrade rtl` alone takes them all, one campaign each, and so does
`faultgrade rtl report`, and the same for `gate`. A testbench that has its test
in itself needs no program: then `faultgrade rtl` alone runs the campaign
`selftest` without one.

`faultgrade status` shows how far each flow has got, what is not current, and
the command to go on with.

`rtl` and `gate` do a step only if its result is not current: run again after
a change, they do what the change makes necessary and no more. They can be
interrupted; the same command continues. `faultgrade.log` in the build
directory has what was on the screen, and under each step what it printed
besides. A campaign is named after the program's file, `selftest` for
`build/selftest.hex`; `--name` gives it another name, and then `report` wants
that name too.

The steps are commands of their own as well:

```sh
faultgrade rtl faults                 # list the signals, cut them into groups
faultgrade rtl waive                  # find the faults without effect (optional, needs Yosys)
faultgrade rtl build                  # the simulators: one without faults, one per group
faultgrade rtl campaign <program>     # inject every fault
faultgrade rtl report <program>       # coverage by unit
```

and on a netlist

```sh
faultgrade rtl build --golden         # the RTL simulator, to compare the netlist with
faultgrade gate netlist               # synthesise the design
faultgrade gate faults                # list the pins, cut them into groups
faultgrade gate build
faultgrade gate campaign <program>
faultgrade gate report <program>
faultgrade gate fmeda <program>
```

A step run on its own says when one it rests on is not current. `--group` and
`--limit` of `campaign` make it a quick look at a part of the faults.

## Documentation

- [doc/testbench.md](doc/testbench.md): what a testbench has to have, what it
  reports, and what a simulator prints
- [doc/config.md](doc/config.md): every field of the configuration
- [doc/flow.md](doc/flow.md): the fault list, the simulators, a campaign,
  faults without effect
- [doc/gate.md](doc/gate.md): the gate-level flow: the netlist, pins as fault
  sites, coverage by instance
- [doc/fault-list.md](doc/fault-list.md): a list of the faults that count,
  in both flows
- [doc/report.md](doc/report.md): reading the report, and looking at single
  faults
- [doc/fmeda.md](doc/fmeda.md): the FMEDA workbook: what it calculates, and
  what its numbers can carry
- [doc/forceable.md](doc/forceable.md): how Verilator forces a signal, and why
  a fault reaches the readers of its signal and nothing else

## Tests

```sh
pip install pytest
python3 -m pytest                 # all of them, half a minute
python3 -m pytest -m "not sim"    # without Verilator, a few seconds
```

The tests marked `sim` run the RTL flow on the example, without Yosys, and
compare the report and the outcome of every fault with
[tests/expected](tests/expected). Those marked `gate` need Yosys as well: the
analysis of faults without effect, the gate-level flow and the FMEDA workbook.
Their figures depend on the version of Yosys; those of tests/expected come
from the OSS CAD Suite that [docker/Dockerfile](docker/Dockerfile) has. A change that is meant to change them writes
them again with `FG_UPDATE_EXPECTED=1 python3 -m pytest tests/test_flow.py`;
the difference goes into the same commit. GitHub runs them on every push, as
[.github/workflows/tests.yml](.github/workflows/tests.yml) says.

## License

Apache License 2.0, see [LICENSE](LICENSE).
