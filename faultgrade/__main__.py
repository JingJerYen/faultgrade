# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Stuck-at fault campaigns for self-tests, on the RTL and on a gate netlist."""

# Nothing before `tools` may need a recent Python: it is the command that says
# that Python is too old.

import argparse
import sys
from pathlib import Path


def _run_options(p):
    p.add_argument("program", type=Path, help="the program; the testbench gets it as +program=")
    p.add_argument("--name", help="name of the campaign (default: file name)")
    p.add_argument("-j", "--jobs", type=int, default=0, help="simulations run at once")
    p.add_argument("--chunk", action="append", help="only these chunks (repeatable)")
    p.add_argument("--limit", type=int, help="at most this many faults per chunk")
    p.add_argument("--fresh", action="store_true", help="discard earlier results of this name")


def _build_options(p):
    p.add_argument("-j", "--jobs", type=int, default=0, help="simulators built at once")
    p.add_argument("--golden", action="store_true", help="only the one without faults")
    p.add_argument("--chunk", action="append", help="besides it, only these (repeatable)")


def _parser():
    ap = argparse.ArgumentParser(prog="faultgrade", description=__doc__)
    ap.add_argument("-c", "--config", type=Path, default=Path("faultgrade.toml"),
                    help="the project's configuration (default: faultgrade.toml)")
    ap.add_argument("--build-dir", type=Path, help="default: build, next to the configuration")
    ap.add_argument("-D", dest="defines", action="append", default=[], metavar="NAME[=VALUE]",
                    help="a macro for the sources, besides those of the configuration")
    sub = ap.add_subparsers(dest="cmd", metavar="command")
    sub.required = True

    sub.add_parser("tools", help="show which tools would be used, and whether they will do")
    sub.add_parser("faults", help="list the fault sites and cut them into chunks")
    sub.add_parser("waive", help="find the faults that cannot have any effect (needs Yosys)")
    _build_options(sub.add_parser("build", help="build the golden simulator and one per chunk"))
    _run_options(sub.add_parser("run", help="run the fault campaign for one program"))
    p = sub.add_parser("report", help="print the coverage of one program")
    p.add_argument("--name", required=True)
    p.add_argument("--csv", type=Path, help="also write one row per fault here")

    # The gate-level flow: the same steps, on a netlist of the design.
    p = sub.add_parser("gate", help="the gate-level flow; `gate -h` lists its steps")
    gate = p.add_subparsers(dest="gate_cmd", metavar="step")
    gate.required = True
    gate.add_parser("netlist", help="synthesise the design to a gate netlist (needs Yosys)")
    gate.add_parser("faults", help="list every pin of every cell and cut the list into chunks")
    _build_options(gate.add_parser("build", help="build the golden simulator and one per chunk"))
    _run_options(gate.add_parser("run", help="run the fault campaign for one program"))
    p = gate.add_parser("report", help="print the coverage of one program")
    p.add_argument("--name", required=True)
    p.add_argument("--csv", type=Path, help="also write one row per fault here")
    p.add_argument("--blocks-csv", type=Path, help="also write one row per instance here")
    p = gate.add_parser("fmeda", help="write the FMEDA workbook of one program")
    p.add_argument("--name", required=True)
    p.add_argument("--out", type=Path, help="write it to this directory, not <build>/gate/fmeda")
    return ap


def _list_faults(cfg) -> int:
    from . import enumerate as enum
    from . import partition
    signals = enum.enumerate_signals(cfg)
    enum.write_signals(signals, cfg.faults_dir / "signals.csv")
    print(enum.summary(signals))
    if not any(s.status == "ok" for s in signals):
        raise RuntimeError(f"there is no signal below {cfg.top}.{cfg.scope}; `scope` in [design] "
                           f"is the path of an instance")
    chunks = partition.partition(signals, cfg.chunk_signals)
    partition.write(chunks, cfg)
    print(f"{len(chunks)} chunks of up to {cfg.chunk_signals} signals, in {cfg.faults_dir}")
    stale = cfg.faults_dir / "waive.csv"
    if stale.exists():
        stale.unlink()
        print("the waive list belonged to the old fault list and was removed; "
              "run `waive` again")
    return 0


def _main(args) -> int:
    from . import config
    cfg = config.load(args.config, args.build_dir, args.defines)

    if args.cmd == "gate":
        from . import gate
        return gate.main(cfg, args)

    if args.cmd == "faults":
        return _list_faults(cfg)

    if args.cmd == "waive":
        from . import waive
        return waive.run(cfg)

    if args.cmd == "build":
        from . import build
        return 1 if build.build_all(cfg, args.jobs, [] if args.golden else args.chunk) else 0

    if args.cmd == "run":
        from . import campaign
        return campaign.run(cfg, args.program, args.name or args.program.stem, args.jobs,
                            args.chunk, args.limit, args.fresh)

    from . import report
    return report.report(cfg, args.name, args.csv)


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if args.cmd == "tools":
        from . import tools
        return tools.main()
    try:
        return _main(args)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except ModuleNotFoundError as e:
        print(f"error: the Python package {e.name} is not there; `faultgrade tools` shows what "
              f"is missing", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
