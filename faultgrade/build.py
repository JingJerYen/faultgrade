# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Build the simulators: one without forceable signals, and one per chunk.

Every simulator is the testbench around the design, as RTL or as a netlist,
with sim/driver.cpp as its main program.
"""

from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import DRIVER, Config, cpus, verilator
from .partition import read_manifest
from .sources import Sources

GOLDEN = "golden"
PREFIX = "Vfaultgrade"
BUILT, UP_TO_DATE, FAILED = "built", "up to date", "FAILED"

# --no-assert: a fault drives the design into states its assertions and
# `unique case` checks rule out, and those would stop the simulation.
_FLAGS = ["--cc", "--exe", "--build", "--vpi", "-O3", "--x-assign", "0", "--x-initial", "0",
          "--no-assert", "-Wno-fatal"]


def sim_binary(cfg: Config, name: str) -> Path:
    return cfg.sim_dir / name / PREFIX


def _command(cfg: Config, name: str, chunk: dict[str, str]) -> list[str]:
    out = cfg.sim_dir / name
    src = cfg.design
    if "netlist" in chunk:
        # The netlist is the whole design. The testbench keeps its macros and
        # the directories of what it includes.
        src = Sources(files=[Path(chunk["netlist"]), Path(chunk["cells"])],
                      incdirs=src.incdirs, defines=src.defines)
    files = [f for f in cfg.testbench_files if f not in src.files]
    return [verilator(), *_FLAGS, *cfg.verilator_flags, "--top-module", cfg.top, "--prefix",
            PREFIX, "-CFLAGS", f"-O2 -std=c++17 -DFAULTGRADE_TOP={cfg.top}", "-Mdir", str(out),
            *([chunk["vlt"]] if "vlt" in chunk else []),
            "-f", str(src.write(cfg.sim_dir / f"{name}.f")), *map(str, files), str(DRIVER)]


def _inputs(out: Path) -> list[Path]:
    """The files Verilator says it read, and the driver."""
    text = (out / f"{PREFIX}__ver.d").read_text()
    return [*(Path(p) for p in text.partition(" : ")[2].split()), DRIVER]


def _up_to_date(stamp: Path, cmd: list[str], binary: Path) -> bool:
    try:
        when = stamp.stat().st_mtime
        return (json.loads(stamp.read_text()) == cmd and binary.exists()
                and all(p.stat().st_mtime <= when for p in _inputs(stamp.parent)))
    except (OSError, ValueError):
        return False


def _build_one(cfg: Config, name: str, chunk: dict[str, str], threads: int) -> tuple[str, str]:
    out, log = cfg.sim_dir / name, cfg.sim_dir / f"{name}.build.log"
    out.mkdir(parents=True, exist_ok=True)
    cmd = _command(cfg, name, chunk)
    stamp = out / "command.json"
    if _up_to_date(stamp, cmd, sim_binary(cfg, name)):
        return name, UP_TO_DATE
    stamp.unlink(missing_ok=True)
    try:
        with open(log, "w") as f:
            rc = subprocess.run([*cmd, "-j", str(threads)], cwd=cfg.root, stdout=f,
                                stderr=subprocess.STDOUT).returncode
    except FileNotFoundError:
        raise RuntimeError(f"cannot run '{cmd[0]}'; set $VERILATOR") from None
    # The precompiled headers are nearly all of what a build leaves behind,
    # about 170 MB, and a campaign has a simulator per chunk.
    for header in out.glob("*.gch"):
        header.unlink()
    if rc != 0 or not sim_binary(cfg, name).exists():
        return name, FAILED
    stamp.write_text(json.dumps(cmd))
    return name, BUILT


def _todo(cfg: Config, chunks: list[str] | None,
          golden: dict[str, str] | None) -> list[tuple[str, dict]]:
    todo = [(GOLDEN, golden or {})]
    if chunks is None or chunks:
        manifest = {c["name"]: c for c in read_manifest(cfg)}
        if unknown := set(chunks or []) - set(manifest):
            raise RuntimeError(f"there is no group {', '.join(sorted(unknown))}")
        todo += [(name, manifest[name]) for name in chunks or manifest]
    return todo


def stale(cfg: Config, golden: dict[str, str] | None = None) -> list[str]:
    """The simulators that a build would make again, without building them."""
    return [name for name, chunk in _todo(cfg, None, golden)
            if not _up_to_date(cfg.sim_dir / name / "command.json",
                               _command(cfg, name, chunk), sim_binary(cfg, name))]


def build(cfg: Config, jobs: int, chunks: list[str] | None = None,
          golden: dict[str, str] | None = None, each=None) -> dict[str, str]:
    """Build what is not up to date; the outcome of each simulator by name.
    `each(name, outcome)` is called as each one is done."""
    todo = _todo(cfg, chunks, golden)
    jobs = max(1, min(jobs or cpus() // 4, len(todo)))
    threads = max(1, cpus() // jobs)
    done = {}
    with ThreadPoolExecutor(jobs) as pool:
        for name, status in pool.map(lambda t: _build_one(cfg, t[0], t[1], threads), todo):
            done[name] = status
            if each:
                each(name, status)
    return done


def build_all(cfg: Config, jobs: int, chunks: list[str] | None = None,
              golden: dict[str, str] | None = None) -> list[str]:
    """Build the golden simulator and those of `chunks`, or of every chunk;
    returns the names of those that failed.

    A chunk of the manifest that names a `netlist` is built from that file
    and the cell models in `cells` instead of the RTL. `golden` gives the same
    two for the golden simulator.
    """
    def each(name: str, status: str) -> None:
        print(f"  {name}: " + (f"FAILED, see {cfg.sim_dir / name}.build.log"
                               if status == FAILED else status), flush=True)

    return [n for n, status in build(cfg, jobs, chunks, golden, each).items()
            if status == FAILED]
