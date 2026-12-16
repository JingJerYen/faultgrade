# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Synthesise the design to a netlist of gates, with Yosys.

The hierarchy is kept while Yosys works: every module is synthesised and
mapped on its own, and only then is the design flattened. A cell therefore
never moves out of the module instance it came from, and its name says which
one that is: `u_alu.U123`. That is what coverage
by block rests on. The price is that nothing is optimised across a module
boundary, which costs about one cell in a hundred.

The cells are Yosys's own gate types (`$_NAND_`, `$_MUX_`, `$_DFFE_PN0P_`,
...), not those of a cell library: no library is needed, and the netlist
depends on no process. Their simulation models are Yosys's `simcells.v`, a
copy of which is put next to the netlist.

Unlike the fault analysis of the RTL flow, this is synthesis as a synthesis
tool does it: SYNTHESIS is defined and `translate_off` regions are left out,
so what is only there for simulation is not in the netlist.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ..config import Config, yosys
from ..netlist import prepare_sources, run_yosys
from . import netlist_dir

# The gates technology mapping may use. All have one output and at most three
# inputs.
GATES = "AND,NAND,OR,NOR,XOR,XNOR,ANDNOT,ORNOT,MUX"

_SLANG_ARGS = ["-Wnone", "--ignore-timing", "--ignore-initial", "--ignore-assertions",
               "--keep-hierarchy"]


def _yosys_share(command: str) -> Path:
    """Yosys's data directory, where simcells.v is."""
    exe = shutil.which(command)
    config = Path(exe).with_name("yosys-config") if exe else None
    if not config or not config.exists():
        raise RuntimeError(f"cannot find yosys-config next to '{command}'; it says where "
                           f"Yosys keeps the simulation models of its cells")
    return Path(subprocess.run([str(config), "--datdir"], capture_output=True, text=True,
                               check=True).stdout.strip())


def synthesise(cfg: Config) -> Path:
    """Run Yosys; returns the flattened netlist it wrote (JSON)."""
    out_dir = netlist_dir(cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    top = cfg.module
    src = prepare_sources(cfg, out_dir)
    read = ["read_slang", "-f", str(src.write(out_dir / "design.f")), "--top", top, *_SLANG_ARGS]
    run_yosys([
        " ".join(read),
        f"hierarchy -top {top}",
        f"synth -top {top}",
        f"abc -g {GATES}",
        # Not -purge, here or below: the names of the RTL stay on the nets
        # even where nothing reads them, and flops are called after them.
        "opt_clean",
        # Names that say nothing about how Yosys came by a cell, and stay the
        # same from run to run: U0, U1, ... in every module.
        "rename -enumerate -pattern U% t:*",
        f"tee -q -o {out_dir / 'stat.txt'} stat",
        f"write_json {out_dir / 'hierarchy.json'}",
        "flatten -noscopeinfo",
        # What a module computes for an output its parent leaves open.
        "opt_clean",
        f"write_json {out_dir / 'netlist.json'}",
    ], out_dir / "synth.ys", out_dir / "yosys.log")
    shutil.copyfile(_yosys_share(yosys()) / "simcells.v", out_dir / "simcells.v")
    return out_dir / "netlist.json"
