# faultgrade

Measures how many stuck-at faults a self-test detects. Every fault is injected
in simulation, one at a time, and the outcome recorded; the report says what
share was noticed, by which mechanism, and which part of the design the rest
is in. There are two fault lists, each with a flow of its own:

- **RTL**: every bit of every signal of the design, stuck at 0 and at 1. Fast,
  and close to the source.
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

[ibex-stl](https://github.com/JingJerYen/ibex-stl), a self-test library for the
Ibex RISC-V core, is measured with it. This was a part of that project first.

Neither the tool nor its figures have been assessed or certified by anybody.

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
python3 -m faultgrade tools     # what is found, and whether it will do
```

It runs from the checkout: put its directory on `PYTHONPATH`, or install it
with `pip install .`, which also gives the command `faultgrade`. A project can
have it as a git submodule, as ibex-stl does.

## The example

[example/](example/) is a small calculator with four registers and a serial
multiplier, and a self-test of three parts that its testbench runs. There is no
processor in it. Both flows take seconds:

```sh
make -C example rtl                   # 880 faults
make -C example gate YOSYS=<path>     # 6,478 faults
```

It is also a start for a project of your own: `faultgrade.toml` and
`tb/tb.sv` are all it takes.

## The steps

In the directory of the project's `faultgrade.toml`:

```sh
faultgrade faults                     # list the signals, cut them into chunks
faultgrade waive                      # find the faults without effect (optional, needs Yosys)
faultgrade build                      # the simulators: one without faults, one per chunk
faultgrade run <program>              # inject every fault
faultgrade report --name <program>    # coverage by unit
```

and on a netlist

```sh
faultgrade build --golden             # the RTL simulator, to compare the netlist with
faultgrade gate netlist               # synthesise the design
faultgrade gate faults                # list the pins, cut them into chunks
faultgrade gate build
faultgrade gate run <program>
faultgrade gate report --name <program>
faultgrade gate fmeda --name <program>
```

`run` can be interrupted; the same command continues. `--chunk` and `--limit`
make it a quick look at a part of the faults.

## Documentation

- [doc/testbench.md](doc/testbench.md): what a testbench has to have, what it
  reports, and what a simulator prints
- [doc/config.md](doc/config.md): every field of the configuration
- [doc/flow.md](doc/flow.md): the fault list, the simulators, a campaign,
  faults without effect
- [doc/gate.md](doc/gate.md): the gate-level flow: the netlist, pins as fault
  sites, coverage by instance
- [doc/report.md](doc/report.md): reading the report, and looking at single
  faults
- [doc/fmeda.md](doc/fmeda.md): the FMEDA workbook: what it calculates, and
  what its numbers can carry
- [doc/forceable.md](doc/forceable.md): how Verilator forces a signal, and why
  a fault reaches the readers of its signal and nothing else

## License

Apache License 2.0, see [LICENSE](LICENSE).
