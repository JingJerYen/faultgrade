# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""What the result of each step depends on, and whether it is still current.

A step that finishes writes a digest of its inputs, the contents of the files
it read and the fields of the configuration it used, to stamps/<step> in the
build directory. The result is current while the same digest comes out of the
inputs as they are now. `faultgrade rtl` does again what is not current; a
single step only says so.

The simulators are not stamped here: the build asks Verilator which files a
simulator was made from, and a campaign keeps the digest of those files with
its results.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import __version__
from .config import DRIVER, TB_PACKAGE, Config


def digest(*parts) -> str:
    """A digest of strings, numbers and files; a file counts by its contents."""
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, Path):
            h.update(str(p).encode())
            try:
                h.update(p.read_bytes())
            except OSError:
                h.update(b"\0missing")
        else:
            h.update(repr(p).encode())
        h.update(b"\0")
    return h.hexdigest()


def _source_files(cfg: Config) -> list[Path]:
    """Every file the design and the testbench may be read from: those listed,
    and what is in the directories of included files."""
    src = cfg.design
    files = [*src.files, *src.libfiles, *cfg.testbench_files]
    if cfg.flist:
        files.append(cfg.flist)
    for d in src.incdirs:
        files += sorted(p for p in d.glob("*") if p.is_file())
    return list(dict.fromkeys(files))


def _sites(cfg: Config) -> str:
    """What decides which faults there are: the sources, and how they are read."""
    # The project's list counts by its contents, and only if there is one.
    return digest(__version__, *_source_files(cfg), cfg.design.defines, cfg.top, cfg.module,
                  cfg.instance, cfg.scope, cfg.exclude, *([cfg.fault_list] if cfg.fault_list
                                                          else []))


def faults(cfg: Config) -> str:
    """The RTL fault list: its faults, how they are cut, and the units in its
    tables."""
    return digest(_sites(cfg), cfg.group_signals, [(u.name, u.prefixes) for u in cfg.units])


# The tools are not among the inputs: which one is used is a matter of the
# environment, and a command run without $YOSYS would otherwise take a result
# made with it for one that is not current.

def waive(cfg: Config) -> str:
    """The analysis of faults without effect: the fault list, and the rewrites."""
    # Not the units, nor how the list is cut: they change no fault's effect, and
    # the analysis can take minutes.
    return digest(_sites(cfg), [(r.file, r.find, r.replace) for r in cfg.rewrites],
                  *(r.file for r in cfg.rewrites))


def netlist(cfg: Config) -> str:
    """The gate netlist: the design's sources, and the rewrites."""
    src = cfg.design
    return digest(__version__, *src.files, *src.libfiles, *(cfg.flist and [cfg.flist] or []),
                  *(f for d in src.incdirs for f in sorted(d.glob("*")) if f.is_file()),
                  src.defines, cfg.module, [(r.file, r.find, r.replace) for r in cfg.rewrites],
                  *(r.file for r in cfg.rewrites))


def gate_faults(cfg: Config, netlist_dir: Path) -> str:
    """The gate fault list: the netlist, and how its pins are cut and named;
    with the project's list, the RTL signals it is matched against as well."""
    return digest(__version__, netlist_dir / "netlist.json", netlist_dir / "hierarchy.json",
                  cfg.instance, cfg.gate_group_sites, [(u.name, u.prefixes) for u in cfg.units],
                  *([_sites(cfg)] if cfg.fault_list else []))


def simulators(binary_dir: Path) -> str | None:
    """What the golden simulator was made from, as Verilator recorded it; the
    fault simulators differ only in which signals can be forced. None if it
    has not been built."""
    from .build import PREFIX
    deps = binary_dir / f"{PREFIX}__ver.d"
    try:
        files = sorted(set(deps.read_text().partition(" : ")[2].split()))
    except OSError:
        return None
    command = binary_dir / "command.json"
    return digest(__version__, command, DRIVER, TB_PACKAGE, *map(Path, files))


def _path(cfg: Config, step: str) -> Path:
    return cfg.build / "stamps" / step


def current(cfg: Config, step: str, value: str) -> bool:
    try:
        return json.loads(_path(cfg, step).read_text())["inputs"] == value
    except (OSError, ValueError, KeyError):
        return False


def record(cfg: Config, step: str, value: str) -> None:
    path = _path(cfg, step)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"inputs": value}) + "\n")


def forget(cfg: Config, step: str) -> None:
    _path(cfg, step).unlink(missing_ok=True)


def write_if_changed(path: Path, text: str) -> bool:
    """Write `text` unless the file holds it already, so that what is built
    from the file is not built again for nothing. True if it was written."""
    data = text.encode()
    try:
        if path.read_bytes() == data:
            return False
    except OSError:
        pass
    path.write_bytes(data)
    return True
