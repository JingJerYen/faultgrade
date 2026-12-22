# The configuration

**English** | [繁體中文](zh-TW/config.md)

A project has one file, `faultgrade.toml`; `-c` names another. Paths in it are
relative to the file. `${NAME}` in a path or text is the value of an environment
variable, and an error if there is none. A field that is not listed here is an
error as well.

What belongs to the machine is not in it: `VERILATOR`, `YOSYS` and
`SAT_SOLVER` in the environment name the tools, and `--build-dir` the directory
for everything that is made (default: `build`, next to the file).

## `[design]`

| field | |
| --- | --- |
| `files` | the source files of the design |
| `flist` | a file list with more of them, see below; one of the two is needed |
| `testbench` | the source files of the testbench, see [testbench.md](testbench.md) |
| `top` | the module of the testbench |
| `module` | the module of the design under test |
| `instance` | the path of that module's instance in the testbench |
| `scope` | every signal below this instance is a fault site of the RTL flow; default: `instance` |
| `defines` | macros, `NAME` or `NAME=VALUE`; `-D` on the command line adds to them |
| `verilator_flags` | more options for Verilator |
| `[[design.rewrite]]` | a fix for a file that Yosys's frontend does not take |

A rewrite has `file`, `find` and `replace`: text that occurs once in the file,
and what to put in its place. It is applied to a copy, for Yosys only. The
sources are not touched, and the simulators are built from them as they are.

### File lists

Verilator, Yosys and pyslang read the same sources. A file list is therefore
read by faultgrade, which gives all three the same absolute paths. It can have

| | |
| --- | --- |
| `path/file.sv` | a source file; packages before what uses them |
| `+incdir+dir` | a directory of included files |
| `-y dir`, `+libext+.sv` | a directory modules are looked for in by name, and the ending of their files |
| `-v file` | a file modules are looked for in |
| `+define+NAME=VALUE` | a macro |
| `-f file`, `-F file` | another file list |
| `//`, `#` | a comment |

Paths are relative to the list they are in.

## `[faults]`

| field | |
| --- | --- |
| `exclude` | signals left out of the RTL fault list: patterns such as `"*.unused_*"` over the path below the testbench |
| `list` | a CSV file of the faults that count, instead of all of them; both flows take it. See [fault-list.md](fault-list.md) |
| `group_signals` | signals per simulator, default 50. A simulator gets slower with each |
| `[[faults.unit]]` | `name` and `prefix`, a list: what a fault is counted under in the tables. The first unit with a prefix that the path starts with; without any it is `other` |

Units are used by both flows. They can be changed at any time: a report
takes them from the configuration as it is, and no campaign is run again.

## `[gate]`

| field | |
| --- | --- |
| `group_sites` | pins per simulator, default 512 |
| `[[gate.part]]` | `name`, `function` and `prefix`: a row of the [FMEDA workbook](fmeda.md). The first part with a prefix that the instance's path starts with |

## `[campaign]`

| field | |
| --- | --- |
| `programs` | the programs `faultgrade rtl` and `faultgrade gate`, and their `campaign` and `report`, take when they are given none; paths of files the testbench gets as `+program=`. Optional, and faultgrade does not make them |
| `tests` | a CSV file that says what the numbers of the program's tests stand for, see [below](#names-for-the-tests). Optional; without it the report has the numbers |
| `hang_factor` | a run is stopped as hung after this many times the fault-free length and 1,000 cycles; default 2.0 |
| `wall_timeout` | the limit for one run in seconds; default 120 |
| `monitor_window` | two numbers, default `[0.5, 1.5]`: the [monitor](testbench.md#the-monitor)'s window is the first times the shortest, to the second times the longest time between two reports of the fault-free run |

### Names for the tests

The program reports a test by its number. `tests` names a file that gives the
numbers names:

```
id,name,group
512,alu_0,alu
513,alu_1,alu
768,mul,
```

| column | |
| --- | --- |
| `id` | the number the program reports, decimal or `0x...` |
| `name` | what `--csv` of the report writes for it |
| `group` | what the table by test of the report has it under: tests of one group are added up there. Optional, and the name if empty |

Lines that start with `#` are left out. A number without a row stays a number.
The file is read when a report is made, so it can be written after the campaign.
If the program's numbers change, a report on an older campaign has the wrong
names.

## `[fmeda]`

Texts for the [workbook](fmeda.md); all optional.

| field | |
| --- | --- |
| `title` | what the workbook is about |
| `safe_if` | what has to hold in the system for the faults without effect to be safe |
| `not_covered` | a list: what else the figures do not cover in this project |
| `[[fmeda.source]]` | a row on where the numbers come from: `name`, and either `text`, or `git`, a checkout whose commit is written down |
