# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""The gate-level flow: the same campaign, on a gate netlist of the design.

    netlist  synthesise the design to gates with Yosys, module by module
    faults   list every pin of every cell, and cut the list into groups
    build    one simulator per group, and one of the netlist as it is
    campaign one simulation per fault
    report   coverage by unit, and by instance of the RTL hierarchy
    fmeda    the same by part of the design, as a workbook for a failure-mode analysis

It is a flow of its own next to the RTL one: its fault list, simulators and
results live under <build>/gate and nothing of the RTL flow is needed to run
it. The testbench, the simulator's main program and the campaign itself are
the same, so the two can be compared.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from ..config import Config


def gate_config(cfg: Config) -> Config:
    """The configuration as the gate-level flow sees it: all under <build>/gate."""
    return dataclasses.replace(cfg, build=cfg.build / "gate")


def netlist_dir(cfg: Config) -> Path:
    """Where `netlist` puts what Yosys made; `cfg` is the gate configuration."""
    return cfg.build / "netlist"


def main(cfg: Config, args, programs) -> int:
    """The `faultgrade gate <step>` commands; `cfg` is the flow's configuration.
    `programs(cfg, args)` says which programs a step is about."""
    from .. import flow, stamps
    rtl, cfg = cfg, gate_config(cfg)
    flow.warn_stale(rtl, args.gate_cmd, cfg)
    if args.gate_cmd == "netlist":
        from . import synth
        inputs = stamps.netlist(cfg)
        out = synth.synthesise(cfg)
        stamps.record(cfg, "netlist", inputs)
        print(f"netlist written to {out}")
        return 0

    if args.gate_cmd == "faults":
        flow.list_gate_faults(cfg)
        return 0

    if args.gate_cmd == "build":
        from .. import build
        from . import sites
        return 1 if build.build_all(
            cfg, args.jobs, [] if args.golden else args.group, sites.golden(cfg)) else 0

    if args.gate_cmd == "campaign":
        from .. import campaign
        from ..partition import read_manifest
        from . import check, sites
        force = sites.forcer(cfg, read_manifest(cfg))
        for program, name in programs(rtl, args)[0]:
            campaign.need_program(rtl, program, "faultgrade gate campaign [program]")
            if not check.against_rtl(rtl, cfg, program):
                return 1
            rc = campaign.run(cfg, program, name, args.jobs, args.group, args.limit,
                              args.fresh, force, "faultgrade gate")
            if rc:
                return rc
        return 0

    rc = 0
    which = programs(rtl, args)[0]
    if len(which) > 1 and (getattr(args, "csv", None) or getattr(args, "blocks_csv", None)):
        raise RuntimeError("a CSV file holds one campaign; give the program as well")
    for i, (_, name) in enumerate(which):
        flow.warn_old_results(cfg, name)
        if args.gate_cmd == "report":
            from . import report
            if i:
                print()
            rc = max(rc, report.report(cfg, name, args.csv, args.blocks_csv))
        else:
            from . import fmeda
            rc = max(rc, fmeda.run(cfg, name, args.out))
    return rc
