# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""`faultgrade rtl`: every step of a flow in order, each only if its result is
not current. What the steps print goes to faultgrade.log in the build
directory; the screen gets a line per step.

    RTL (run)                    gate
    1. Fault list                1. RTL golden simulator, to check the netlist
    2. Waive analysis (Yosys)    2. Netlist (Yosys)
    3. Simulators                3. Fault list
    4. Campaign                  4. Simulators
    5. Coverage                  5. Netlist against the RTL
                                 6. Campaign
                                 7. Coverage
                                 8. FMEDA workbook (openpyxl)

The single steps are commands of their own as well. They say when a step
before them is not current, and leave it at that.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from . import __version__, stamps, ui
from .build import FAILED, GOLDEN
from .config import Config, find_solver, yosys


# The single steps, with what they leave behind for the ones after.

def list_faults(cfg: Config) -> list[dict]:
    """`faultgrade rtl faults`: list the signals and cut them into groups."""
    from . import enumerate as enum
    from . import partition
    inputs = stamps.faults(cfg)
    signals = enum.enumerate_signals(cfg)
    listing = cfg.faults_dir / "signals.csv"
    enum.write_signals(signals, listing)
    print(enum.summary(signals))
    if not any(s.status == "ok" for s in signals):
        raise RuntimeError(f"there is no signal below {cfg.top}.{cfg.scope}; `scope` in [design] "
                           f"is the path of an instance")
    from . import faultlist
    signals, picked, listed = faultlist.apply(cfg, signals)
    if listed:
        print(f"{listed['file']}: {listed['faults']} of the {listed['all']} faults, of "
              f"{_n(len(picked), 'signal')}")
    chunks = partition.partition(signals, cfg.group_signals)
    partition.write(chunks, cfg, picked, listed)
    print(f"{len(chunks)} groups of up to {cfg.group_signals} signals, a simulator each, in "
          f"{ui.shown(cfg.faults_dir)}")
    old_waive = cfg.faults_dir / "waive.csv"
    # It stays if the faults are the same: the units and the groups change nothing.
    if old_waive.exists() and not stamps.current(cfg, "waive", stamps.waive(cfg)):
        old_waive.unlink()
        stamps.forget(cfg, "waive")
        print("the waive list belonged to the old fault list and was removed; "
              "run `faultgrade rtl waive` again")
    stamps.record(cfg, "faults", inputs)
    return partition.read_manifest(cfg)


def waive_faults(cfg: Config) -> int:
    """`faultgrade rtl waive`: the analysis of faults without effect."""
    from . import waive
    inputs = stamps.waive(cfg)
    rc = waive.run(cfg)
    if rc == 0:
        stamps.record(cfg, "waive", inputs)
    return rc


def _stale(cfg: Config, step: str, inputs: str) -> bool:
    """A step was done, and not from the inputs as they are now. A step done
    by a faultgrade that kept no record counts as current."""
    return (cfg.build / "stamps" / step).exists() and not stamps.current(cfg, step, inputs)


def warn_stale(cfg: Config, before: str, gate: Config | None = None) -> None:
    """Before a single step: say which of the steps it rests on are not current.
    `before` is the step about to run; `gate` the gate configuration, for one of
    the gate-level flow."""
    order = ["faults", "waive", "build", "campaign", "report"]
    if gate is None:
        later = order[order.index(before) + 1:]
        if "faults" not in later and before != "faults" and \
                _stale(cfg, "faults", stamps.faults(cfg)):
            ui.warn("the fault list is not current: made from other sources or settings; "
                    "`faultgrade rtl faults` makes it again, or `faultgrade rtl` does every step that is needed")
        if before in ("campaign", "report") and (cfg.faults_dir / "waive.csv").exists() and \
                _stale(cfg, "waive", stamps.waive(cfg)):
            ui.warn("the waive list is not current: made from another fault list; "
                    "`faultgrade rtl waive` makes it again")
        if before == "campaign" and (cfg.sim_dir / GOLDEN).exists():
            from .build import stale
            if old := stale(cfg):
                ui.warn(f"{len(old)} simulators are older than their sources; `faultgrade rtl build` "
                        f"builds them again")
        return
    from .gate import netlist_dir, sites
    netlist_old = _stale(gate, "netlist", stamps.netlist(gate))
    if before != "netlist" and netlist_old:
        ui.warn("the netlist is not current: made from other sources; "
                "`faultgrade gate netlist` makes it again")
    if before in ("build", "campaign", "report", "fmeda") and \
            _stale(gate, "faults", stamps.gate_faults(gate, netlist_dir(gate))):
        ui.warn("the gate fault list is not current: made from another netlist or other "
                "settings; `faultgrade gate faults` makes it again")
    if before == "campaign" and (gate.sim_dir / GOLDEN).exists():
        from .build import stale
        if old := stale(gate, sites.golden(gate)):
            ui.warn(f"{len(old)} gate simulators are older than their sources; "
                    f"`faultgrade gate build` builds them again")


def warn_old_results(cfg: Config, name: str) -> None:
    """Before a report: were the results got with the simulators as they are now?"""
    from . import db
    from .campaign import campaign_db
    con = db.connect(campaign_db(cfg, name))
    row = con.execute("SELECT inputs FROM program").fetchone()
    con.close()
    now = stamps.simulators(cfg.sim_dir / GOLDEN)
    if row and row[0] and now and row[0] != now:
        ui.warn("these results were got with simulators built from other sources than those "
                "there are now; the campaign has to run again to be current")


# faultgrade rtl

def _command_line() -> str:
    """The command as it was given, and when: the first line of the log."""
    import datetime
    import sys
    when = datetime.datetime.now().isoformat(sep=" ", timespec="seconds")
    return f"$ faultgrade {' '.join(sys.argv[1:])}    ({when})"


def _header(cfg: Config) -> None:
    print(f"faultgrade {__version__}: design {cfg.module}, instance {cfg.top}.{cfg.instance}, "
          f"{ui.shown(cfg.path or cfg.root / 'faultgrade.toml')}")
    print()


def _faults_count(manifest: list[dict]) -> int:
    return sum(c["faults"] for c in manifest)


def _faults_text(cfg: Config, manifest: list[dict]) -> str:
    """`880 faults, 4 groups`, or with the project's list
    `138 of 880 faults, in faults.csv; 2 groups`."""
    from .faultlist import info
    listed = info(cfg)
    groups = _n(len(manifest), "group")
    if listed:
        return f"{_faults_count(manifest)} of {listed['all']} faults, in {listed['file']}; {groups}"
    return f"{_faults_count(manifest)} faults, {groups}"


def _yosys_missing() -> str | None:
    if not shutil.which(yosys()):
        return "Yosys not found (set YOSYS)"
    try:
        find_solver()
    except RuntimeError:
        return "SAT solver not found (set SAT_SOLVER)"
    return None


def _simulators(cfg: Config, number: str, log: Path, jobs: int,
                golden: dict | None = None, only_golden: bool = False) -> bool:
    from . import build
    ui.begin(number)
    start = time.monotonic()
    with ui.details():
        done = build.build(cfg, jobs, [] if only_golden else None, golden)
    built = [n for n, s in done.items() if s == build.BUILT]
    failed = [n for n, s in done.items() if s == FAILED]
    if failed:
        ui.end(f"{len(failed)} of {len(done)} FAILED")
        for n in failed:
            ui.note(f"{n}: see {ui.shown(cfg.sim_dir / n)}.build.log")
        return False
    took = ui.duration(time.monotonic() - start)
    if only_golden:
        ui.end(f"built in {took}" if built else "up to date")
    elif not built:
        ui.end(f"1 golden, {_n(len(done) - 1, 'fault simulator')}; up to date")
    else:
        ui.end(f"1 golden, {_n(len(done) - 1, 'fault simulator')}; {len(built)} built in {took}")
    return True


def _campaign_and_coverage(cfg: Config, program: Path, name: str, jobs: int, fresh: bool,
                           number: int, log: Path, **kw) -> int:
    from . import campaign, report
    ui.step(f"{number}. Campaign {name}", ui.shown(program) if program else "no program")
    rc = campaign.run(cfg, program, name, jobs, None, None, fresh, number=f"{number}.",
                      discard_stale=True, **kw)
    if rc:
        return rc
    lines = report.summary(cfg, name)
    ui.step(f"{number + 1}. Coverage {name}", lines[0])
    for line in lines[1:]:
        ui.note(line)
    return 0


def _check_programs(programs: list[tuple[Path | None, str]]) -> None:
    """Before any step: every program is there. faultgrade does not make them."""
    for program, _ in programs:
        if program and not program.is_file():
            raise RuntimeError(f"there is no program {ui.shown(program)}; it has to be made "
                               f"before the campaign")
    names = [n for _, n in programs]
    if len(set(names)) != len(names):
        raise RuntimeError(f"two programs have the same name: {', '.join(names)}; the name of "
                           f"a campaign is the program's file name")


def _footer(command: str, programs: list[tuple[Path, str]], listed: bool, log: Path) -> None:
    print()
    if listed:
        print(f"Full report: {command}")
    else:
        for program, name in programs:
            print(f"Full report: {command} {_which(program, name)}".rstrip())
    print(f"Log:         {ui.shown(log)}")


def run_rtl(cfg: Config, programs: list[tuple[Path, str]], jobs: int, fresh: bool,
            listed: bool = False) -> int:
    """`programs`: each with the name of its campaign. `listed`: they are the
    programs of the configuration, which `report` takes without being told.
    What it prints goes to faultgrade.log as well, with what each step printed
    besides under its line."""
    log = cfg.build / "faultgrade.log"
    with ui.logged_to(log, _command_line()):
        _check_programs(programs)
        return _run_rtl(cfg, programs, jobs, fresh, listed, log)


def _run_rtl(cfg: Config, programs: list[tuple[Path, str]], jobs: int, fresh: bool,
             listed: bool, log: Path) -> int:
    _header(cfg)

    from .partition import read_manifest
    if stamps.current(cfg, "faults", stamps.faults(cfg)) and \
            (cfg.faults_dir / "manifest.json").exists():
        manifest = read_manifest(cfg)
        ui.step("1. Fault list", f"{_faults_text(cfg, manifest)}; up to date")
    else:
        ui.begin("1. Fault list")
        start = time.monotonic()
        with ui.details():
            manifest = list_faults(cfg)
        ui.end(f"{_faults_text(cfg, manifest)}; made in "
               f"{ui.duration(time.monotonic() - start)}")

    from . import waive
    waived = cfg.faults_dir / "waive.csv"
    if stamps.current(cfg, "waive", stamps.waive(cfg)) and waived.exists():
        ui.step("2. Waive analysis", f"{len(waive.read(waived))} faults without effect; "
                f"up to date")
    elif missing := _yosys_missing():
        if waived.exists():
            waived.unlink()
            stamps.forget(cfg, "waive")
            ui.step("2. Waive analysis", f"skipped: {missing}; the old waive list, which is "
                    f"not current, was removed")
        else:
            ui.step("2. Waive analysis", f"skipped: {missing}")
    else:
        ui.begin("2. Waive analysis")
        start = time.monotonic()
        with ui.details():
            rc = waive_faults(cfg)
        if rc:
            ui.end(f"FAILED; see {ui.shown(log)}")
            return rc
        ui.end(f"{len(waive.read(waived))} faults without effect; made in "
               f"{ui.duration(time.monotonic() - start)}")

    if not _simulators(cfg, "3. Simulators", log, jobs):
        return 1
    for i, (program, name) in enumerate(programs):
        rc = _campaign_and_coverage(cfg, program, name, jobs, fresh, 4 + 2 * i, log)
        if rc:
            return rc
    _footer("faultgrade rtl report", programs, listed, log)
    return 0


def run_gate(rtl: Config, cfg: Config, programs: list[tuple[Path, str]], jobs: int,
             fresh: bool, listed: bool = False) -> int:
    """`cfg` is the gate configuration, `rtl` the one of the RTL flow."""
    log = cfg.build / "faultgrade.log"
    with ui.logged_to(log, _command_line()):
        _check_programs(programs)
        return _run_gate(rtl, cfg, programs, jobs, fresh, listed, log)


def _run_gate(rtl: Config, cfg: Config, programs: list[tuple[Path, str]], jobs: int,
              fresh: bool, listed: bool, log: Path) -> int:
    from .gate import check, netlist_dir, sites, synth
    from .partition import read_manifest
    _header(rtl)

    if not _simulators(rtl, "1. RTL golden simulator", log, jobs, only_golden=True):
        return 1

    if stamps.current(cfg, "netlist", stamps.netlist(cfg)) and \
            (netlist_dir(cfg) / "netlist.json").exists():
        ui.step("2. Netlist", "up to date")
    else:
        if missing := (None if shutil.which(yosys()) else "Yosys not found (set YOSYS)"):
            raise RuntimeError(f"the gate-level flow needs Yosys: {missing}")
        ui.begin("2. Netlist")
        start = time.monotonic()
        inputs = stamps.netlist(cfg)
        with ui.details():
            synth.synthesise(cfg)
        stamps.record(cfg, "netlist", inputs)
        ui.end(f"made in {ui.duration(time.monotonic() - start)}")

    if stamps.current(cfg, "faults", stamps.gate_faults(cfg, netlist_dir(cfg))) and \
            (cfg.faults_dir / "manifest.json").exists():
        manifest = read_manifest(cfg)
        ui.step("3. Fault list", f"{_faults_text(cfg, manifest)}; up to date")
    else:
        ui.begin("3. Fault list")
        with ui.details():
            manifest = list_gate_faults(cfg)
        ui.end(_faults_text(cfg, manifest))

    if not _simulators(cfg, "4. Simulators", log, jobs, sites.golden(cfg)):
        return 1

    ui.begin("5. Netlist against the RTL")
    from .campaign import need_program
    for program, _ in programs:
        need_program(rtl, program, "faultgrade gate [program]")
        with ui.details():
            same = check.against_rtl(rtl, cfg, program)
        if not same:
            ui.end(f"they DIFFER on {_named(program)}; see {ui.shown(log)}")
            return 1
    ui.end("identical on " + (_named(programs[0][0]) if len(programs) == 1
                              else f"all {len(programs)} programs"))
    force = sites.forcer(cfg, read_manifest(cfg))
    number = 6
    for program, name in programs:
        rc = _campaign_and_coverage(cfg, program, name, jobs, fresh, number, log,
                                    force=force, command="faultgrade gate")
        if rc:
            return rc
        number += 2

    try:
        import openpyxl  # noqa: F401
    except ModuleNotFoundError:
        ui.step(f"{number}. FMEDA workbook", "skipped: the Python package openpyxl is not there")
    else:
        from .gate import fmeda
        ui.begin(f"{number}. FMEDA workbook")
        for _, name in programs:
            with ui.details():
                rc = fmeda.run(cfg, name)
            if rc:
                ui.end(f"FAILED; see {ui.shown(log)}")
                return rc
        ui.end(ui.shown(cfg.build / "fmeda"))
    _footer("faultgrade gate report", programs, listed, log)
    return 0


def list_gate_faults(cfg: Config) -> list[dict]:
    """`faultgrade gate faults`: every pin of every cell, cut into groups."""
    from .gate import design, netlist_dir, sites
    inputs = stamps.gate_faults(cfg, netlist_dir(cfg))
    netlist = design.load(netlist_dir(cfg) / "netlist.json",
                          netlist_dir(cfg) / "hierarchy.json", cfg.module)
    found, mapped = sites.list_sites(cfg, netlist)
    listed = None
    if mapped:
        import os
        listed = {"file": os.path.relpath(cfg.fault_list, cfg.root), "faults": 2 * len(found),
                  "all": 2 * sum(len(c.pins) for c in netlist.cells)}
        rows = [f"{_n(mapped.signals, 'signal')}, {mapped.signals - len(mapped.missing)} of "
                f"them in the netlist"] if mapped.signals else []
        rows += [_n(mapped.instances, "instance")] if mapped.instances else []
        print(f"{listed['file']}: {' and '.join(rows)}; {len(mapped.cells)} of the "
              f"{len(netlist.cells)} cells")
        if mapped.missing:
            print(f"  not in the netlist: {', '.join(mapped.missing[:8])}"
                  + (f" and {len(mapped.missing) - 8} more" if len(mapped.missing) > 8 else ""))
        most = sorted(mapped.per_bit, key=lambda r: -r[2])[:3]
        if most:
            print("  most cells: " + ", ".join(f"{s}[{b}] {n}" for s, b, n, _ in most))
        print(f"  the cells of each bit: {ui.shown(cfg.faults_dir / 'from-list.csv')}")
        if not found:
            raise RuntimeError(f"no cell of the netlist is made by a signal of "
                               f"{listed['file']}")
    chunks = sites.write(cfg, netlist, found, listed)
    text = sites.summary(cfg, netlist, found)
    (cfg.faults_dir / "summary.txt").write_text(text + "\n")
    print(text)
    print(f"{len(found)} pins, {2 * len(found)} faults; {len(chunks)} groups of up to "
          f"{cfg.gate_group_sites} pins, a simulator each, in {ui.shown(cfg.faults_dir)}")
    stamps.record(cfg, "faults", inputs)
    return chunks


def _n(count: int, thing: str) -> str:
    return f"{count} {thing}{'s' * (count != 1)}"


def _which(program: Path | None, name: str) -> str:
    from .campaign import which
    return which(program, name)


def _named(program: Path | None) -> str:
    return ui.shown(program) if program else "the testbench without a program"


# faultgrade status

def _stamped(cfg: Config, step: str, inputs: str, output: Path) -> tuple[str, bool]:
    """How a stamped step stands, and whether the whole flow would do it."""
    if not output.exists():
        return "not made", True
    if stamps.current(cfg, step, inputs):
        return "current", False
    if not (cfg.build / "stamps" / step).exists():
        return "made, with no record of its inputs, so made again", True
    return "NOT CURRENT: made from other inputs", True


def _sim_state(cfg: Config, golden: dict | None = None) -> tuple[str, bool]:
    from . import build
    if not (cfg.sim_dir / GOLDEN).exists():
        return "not built", True
    try:
        old = build.stale(cfg, golden)
    except FileNotFoundError:
        return "not built", True
    total = 1 + len(build.read_manifest(cfg))
    if not old:
        return f"current: 1 golden, {_n(total - 1, 'fault simulator')}", False
    return f"NOT CURRENT: {len(old)} of {total} older than their sources", True


def _campaign_state(cfg: Config, name: str, program: Path | None) -> tuple[str, bool]:
    import hashlib
    from . import db
    from .campaign import campaign_dir
    path = campaign_dir(cfg, name) / "results.db"
    if not path.exists():
        return "not started", True
    try:
        con = db.connect(path)
    except RuntimeError:
        return "NOT CURRENT: made by another version of faultgrade", True
    total = con.execute("SELECT COUNT(*) FROM fault").fetchone()[0]
    have = con.execute("SELECT COUNT(*) FROM result").fetchone()[0]
    row = con.execute("SELECT sha256, inputs FROM program").fetchone()
    con.close()
    why = []
    if row and program and program.is_file() and \
            hashlib.sha256(program.read_bytes()).hexdigest() != row[0]:
        why.append("the program has changed")
    now = stamps.simulators(cfg.sim_dir / GOLDEN)
    if row and row[1] and now and row[1] != now:
        why.append("the simulators were built from other sources")
    if (cfg.faults_dir / "manifest.json").exists():
        from .partition import read_manifest
        if _faults_count(read_manifest(cfg)) != total:
            why.append("the fault list has changed")
    if why:
        return f"NOT CURRENT: {'; '.join(why)}", True
    if have < total:
        return f"{have} of {total} faults have a result; the rest are to come", True
    return f"complete: {total} faults", False


def _campaigns(cfg: Config) -> list[tuple[str, Path | None]]:
    """The programs of the configuration, and every campaign there is."""
    from .campaign import campaign_dir
    found = [(p.stem, p) for p in cfg.programs]
    there = sorted(p.parent.name for p in campaign_dir(cfg, "x").parent.glob("*/results.db"))
    found += [(n, None) for n in there if n not in {n for n, _ in found}]
    if not found:
        # What the whole flow does with no program.
        from .campaign import NO_PROGRAM
        found = [(NO_PROGRAM, None)]
    return found


def status(rtl: Config, gate: Config) -> int:
    """`faultgrade status`: how far each flow has got, and what to do next."""
    from .gate import netlist_dir, sites
    _header(rtl)
    todo = {"rtl": False, "gate": False}

    def show(flow: str, text: str, state: tuple[str, bool], indent: int = 0) -> None:
        ui.step(text, state[0], indent)
        todo[flow] |= state[1]

    print("RTL flow")
    show("rtl", "1. Fault list", _stamped(rtl, "faults", stamps.faults(rtl),
                                          rtl.faults_dir / "manifest.json"))
    waived = rtl.faults_dir / "waive.csv"
    missing = _yosys_missing()
    if waived.exists() or not missing:
        show("rtl", "2. Waive analysis", _stamped(rtl, "waive", stamps.waive(rtl), waived))
    else:
        ui.step("2. Waive analysis", f"not made; optional: {missing}")
    show("rtl", "3. Simulators", _sim_state(rtl))
    campaigns = _campaigns(rtl)
    for name, program in campaigns:
        show("rtl", f"4. Campaign {name}", _campaign_state(rtl, name, program))

    if gate.build.exists():
        print()
        print("Gate-level flow")
        show("gate", "1. Netlist", _stamped(gate, "netlist", stamps.netlist(gate),
                                           netlist_dir(gate) / "netlist.json"))
        show("gate", "2. Fault list", _stamped(gate, "faults",
                                               stamps.gate_faults(gate, netlist_dir(gate)),
                                               gate.faults_dir / "manifest.json"))
        golden = None
        if (gate.faults_dir / "manifest.json").exists():
            golden = sites.golden(gate)
        show("gate", "3. Simulators", _sim_state(gate, golden) if golden
             else ("not built", True))
        for name, program in _campaigns(gate):
            show("gate", f"4. Campaign {name}", _campaign_state(gate, name, program))

    print()
    # Campaigns there are but not listed were given their program by hand.
    from .campaign import NO_PROGRAM
    program = "" if rtl.programs or [n for n, _ in campaigns] == [NO_PROGRAM] else " [program]"
    if todo["rtl"]:
        print(f"Next: faultgrade rtl{program}")
    elif todo["gate"]:
        print(f"Next: faultgrade gate{program}")
    else:
        print("Next: faultgrade rtl report" + program
              + (", faultgrade gate report" if gate.build.exists() else ""))
    return 0
