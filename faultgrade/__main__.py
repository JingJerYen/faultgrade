# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Stuck-at fault campaigns for self-tests, on the RTL and on a gate netlist."""

# Nothing before `tools` may need a recent Python: it is the command that says
# that Python is too old.

import argparse
import sys
from pathlib import Path


_PROGRAM_HELP = ("the program, which the testbench gets as +program=; default: the programs "
                 "of [campaign] in the configuration, or none if it lists none")


def _campaign_options(p):
    p.add_argument("program", type=Path, nargs="?", help=_PROGRAM_HELP)
    p.add_argument("--name", help="name of the campaign (default: file name)")
    p.add_argument("-j", "--jobs", type=int, default=0, help="simulations run at once")
    p.add_argument("--group", action="append", help="only these groups (repeatable)")
    p.add_argument("--limit", type=int, help="at most this many faults per group")
    p.add_argument("--fresh", action="store_true", help="discard earlier results of this name")


def _name_options(p):
    """Which campaign: the program it ran, or its name, as `run` has them."""
    p.add_argument("program", type=Path, nargs="?",
                   help="the program the campaign ran, whose file name is the campaign's; "
                        "default: the programs of [campaign] in the configuration, or "
                        "the campaign without a program")
    p.add_argument("--name", help="name of the campaign, as given to the flow or `campaign`")


def _programs(cfg, args) -> tuple[list[tuple[Path | None, str]], bool]:
    """The programs a command is about, each with the name of its campaign,
    and whether they are those of the configuration."""
    if args.program:
        return [(args.program, args.name or args.program.stem)], False
    if args.name and args.cmd in ("report", "gate") and \
            getattr(args, "gate_cmd", "report") in ("report", "fmeda"):
        return [(None, args.name)], False
    if not cfg.programs:
        # A testbench that reads no program.
        from .campaign import NO_PROGRAM
        return [(None, args.name or NO_PROGRAM)], False
    if args.name:
        if len(cfg.programs) > 1:
            raise RuntimeError("--name names one campaign, and the configuration lists "
                               f"{len(cfg.programs)} programs; give the program as well")
        return [(cfg.programs[0], args.name)], True
    return [(p, p.stem) for p in cfg.programs], True


def _run_options(p):
    p.add_argument("program", type=Path, nargs="?", help=_PROGRAM_HELP)
    p.add_argument("--name", help="name of the campaign (default: file name)")
    p.add_argument("-j", "--jobs", type=int, default=0, help="simulations run at once")
    p.add_argument("--fresh", action="store_true", help="discard earlier results of this name")


_STEPS = {"rtl": ("faults", "waive", "build", "campaign", "report"),
          "gate": ("netlist", "faults", "build", "campaign", "report", "fmeda")}
_FLOW_NAME = {"rtl": "RTL flow", "gate": "gate-level flow"}
# Commands that were there before the two flows were commands of their own.
_MOVED = {"run": "faultgrade rtl [program]", "faults": "faultgrade rtl faults",
          "waive": "faultgrade rtl waive", "build": "faultgrade rtl build",
          "campaign": "faultgrade rtl campaign", "report": "faultgrade rtl report"}


def _build_options(p):
    p.add_argument("-j", "--jobs", type=int, default=0, help="simulators built at once")
    p.add_argument("--golden", action="store_true", help="only the one without faults")
    p.add_argument("--group", action="append", help="besides it, only the simulators of "
                   "these groups (repeatable)")


class _Parser(argparse.ArgumentParser):
    """A command or step that is not there gets the list of those that are,
    not argparse's one line."""

    def error(self, message):
        import re
        m = re.search(r"invalid choice: '([^']*)'", message)
        if m and self.prog == "faultgrade":
            if m[1] in _MOVED:
                self.exit(2, f"faultgrade: `{m[1]}` is now `{_MOVED[m[1]]}`\n")
            self.exit(2, f"faultgrade: there is no command '{m[1]}'\n\n{_OVERVIEW}\n")
        flow = self.prog.split()[-1]
        if m and flow in _STEPS:
            self.exit(2, f"faultgrade {flow}: there is no step '{m[1]}'\n\n"
                         f"{_steps(self, flow)}\n")
        super().error(message)


def _parser():
    ap = _Parser(prog="faultgrade", description=__doc__)
    ap.add_argument("-c", "--config", type=Path, default=Path("faultgrade.toml"),
                    help="the project's configuration (default: faultgrade.toml)")
    ap.add_argument("--build-dir", type=Path, help="default: build, next to the configuration")
    ap.add_argument("-D", dest="defines", action="append", default=[], metavar="NAME[=VALUE]",
                    help="a macro for the sources, besides those of the configuration")
    sub = ap.add_subparsers(dest="cmd", metavar="{init,rtl,gate,status,tools}")

    p = sub.add_parser("init", help="write a configuration and a testbench for a design")
    p.add_argument("files", type=Path, nargs="*", help="the source files of the design")
    p.add_argument("--top", required=True, help="the module of the design")
    p.add_argument("-f", dest="flist", type=Path, help="a file list with the sources")
    p.add_argument("--clock", help="the clock input (default: found by its name)")
    p.add_argument("--reset", help="the reset input, or none (default: found by its name)")
    p.add_argument("--reset-polarity", choices=("low", "high"),
                   help="what the reset is active at (default: from its name)")
    p.add_argument("--force", action="store_true", help="overwrite the files if they are there")

    # The two flows: each one a command, alone for all of its steps, with a
    # step for that one. main() puts in `run` when no step is named.
    def flow(name: str, text: str):
        steps = "{" + ",".join(_STEPS[name]) + "}"
        p = sub.add_parser(name, help=f"every step of the {text}, or one of them",
                           usage=f"faultgrade {name} [program] [--name NAME] [-j JOBS] [--fresh]"
                                 f"\n       faultgrade {name} {steps} ...")
        steps_of = p.add_subparsers(dest=f"{name}_cmd", metavar=steps)
        _run_options(steps_of.add_parser("run"))
        return steps_of

    rtl = flow("rtl", "RTL flow")
    rtl.add_parser("faults", help="list the fault sites and cut them into groups")
    rtl.add_parser("waive", help="find the faults that cannot have any effect (needs Yosys)")
    _build_options(rtl.add_parser("build", help="build the golden simulator and one per group"))
    _campaign_options(rtl.add_parser("campaign", help="run the fault campaign for one program"))
    p = rtl.add_parser("report", help="print the coverage of one program")
    _name_options(p)
    p.add_argument("--csv", type=Path, help="also write one row per fault here")

    gate = flow("gate", "gate-level flow, with the FMEDA workbook")
    gate.add_parser("netlist", help="synthesise the design to a gate netlist (needs Yosys)")
    gate.add_parser("faults", help="list every pin of every cell and cut the list into groups")
    _build_options(gate.add_parser("build", help="build the golden simulator and one per group"))
    _campaign_options(gate.add_parser("campaign", help="run the fault campaign for one program"))
    p = gate.add_parser("report", help="print the coverage of one program")
    _name_options(p)
    p.add_argument("--csv", type=Path, help="also write one row per fault here")
    p.add_argument("--blocks-csv", type=Path, help="also write one row per instance here")
    p = gate.add_parser("fmeda", help="write the FMEDA workbook of one program")
    _name_options(p)
    p.add_argument("--out", type=Path, help="write it to this directory, not <build>/gate/fmeda")

    sub.add_parser("status", help="how far each flow has got, and what to do next")
    sub.add_parser("tools", help="show which tools would be used, and whether they will do")
    return ap


def _main(args) -> int:
    if args.cmd == "init":
        from . import init
        return init.main(args)
    from . import config, flow
    cfg = config.load(args.config, args.build_dir, args.defines)

    if args.cmd == "run":
        programs, listed = _programs(cfg, args)
        return flow.run_rtl(cfg, programs, args.jobs, args.fresh, listed)

    if args.cmd == "gate" and args.gate_cmd == "run":
        from .gate import gate_config
        programs, listed = _programs(cfg, args)
        return flow.run_gate(cfg, gate_config(cfg), programs, args.jobs, args.fresh, listed)

    if args.cmd == "status":
        from .gate import gate_config
        return flow.status(cfg, gate_config(cfg))

    if args.cmd == "gate":
        from . import gate
        return gate.main(cfg, args, _programs)

    if args.cmd == "faults":
        flow.list_faults(cfg)
        return 0

    flow.warn_stale(cfg, args.cmd)
    if args.cmd == "waive":
        return flow.waive_faults(cfg)

    if args.cmd == "build":
        from . import build
        return 1 if build.build_all(cfg, args.jobs, [] if args.golden else args.group) else 0

    if args.cmd == "campaign":
        from . import campaign
        rc = 0
        for program, name in _programs(cfg, args)[0]:
            rc = rc or campaign.run(cfg, program, name, args.jobs, args.group, args.limit,
                                    args.fresh)
        return rc

    from . import report
    rc = 0
    programs = _programs(cfg, args)[0]
    if args.csv and len(programs) > 1:
        raise RuntimeError("--csv writes one campaign; give the program as well")
    for i, (_, name) in enumerate(programs):
        if i:
            print()
        flow.warn_old_results(cfg, name)
        rc = max(rc, report.report(cfg, name, args.csv))
    return rc


_OVERVIEW = """\
faultgrade: stuck-at fault campaigns for self-tests, on the RTL and on a gate netlist

  faultgrade init --top MODULE FILES...    write faultgrade.toml and a testbench to start from
  faultgrade rtl [program]                 every step of the RTL flow, and the coverage
  faultgrade gate [program]                every step of the gate-level flow, and the FMEDA workbook
  faultgrade status                        how far each flow has got, and what to do next
  faultgrade tools                         which tools are there, and whether they will do

One step at a time:
  faultgrade rtl  faults | waive | build | campaign | report
  faultgrade gate netlist | faults | build | campaign | report | fmeda

faultgrade COMMAND -h gives the options of a command."""


def _steps(parser, flow: str) -> str:
    """The steps of a flow, one line each, from their help."""
    group = parser._subparsers._group_actions[0]
    lines = [f"The steps of the {_FLOW_NAME[flow]}, in order; `faultgrade {flow} [program]` does "
             f"them all.", ""]
    lines += [f"  faultgrade {flow} {a.dest:<10} {a.help}" for a in group._choices_actions]
    lines += ["", f"faultgrade {flow} STEP -h gives the options of a step."]
    return "\n".join(lines)


def _whole_flow(argv: list[str]) -> list[str]:
    """`faultgrade rtl|gate [program] ...` is every step of the flow: `run` is
    put in after the flow when no step is named. A word that is no step and no
    file, such as a step mistyped, is left for the parser to say so."""
    i = 0
    while i < len(argv) and argv[i].startswith("-"):
        i += 2 if argv[i] in ("-c", "--config", "--build-dir", "-D") else 1
    if i >= len(argv) or argv[i] not in _STEPS:
        return argv
    rest = argv[i + 1:]
    if any(t in _STEPS[argv[i]] or t in ("run", "-h", "--help") for t in rest):
        return argv
    words, skip = [], False
    for t in rest:
        if not skip and not t.startswith("-"):
            words.append(t)
        skip = t in ("-j", "--jobs", "--name")
    if words and not Path(words[0]).exists() and not set("/.") & set(words[0]):
        return argv
    return argv[:i + 1] + ["run"] + rest


def main(argv=None) -> int:
    ap = _parser()
    args = ap.parse_args(_whole_flow(list(sys.argv[1:] if argv is None else argv)))
    if args.cmd is None:
        print(_OVERVIEW)
        return 0
    if args.cmd == "rtl":
        # The steps of the RTL flow are handled under their own names.
        args.cmd = args.rtl_cmd
    if args.cmd == "tools":
        from . import tools
        return tools.main()
    try:
        return _main(args)
    except RuntimeError as e:
        from . import ui
        ui.close()
        print(f"error: {e}", file=sys.stderr)
        return 1
    except ModuleNotFoundError as e:
        print(f"error: the Python package {e.name} is not there; `faultgrade tools` shows what "
              f"is missing", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
