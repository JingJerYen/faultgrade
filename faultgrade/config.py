# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""A project's configuration file (faultgrade.toml) and the directories the flow
works in. doc/config.md has every field.

What belongs to the machine and not to the project is taken from the
environment: VERILATOR, YOSYS and SAT_SOLVER name the tools.
"""

from __future__ import annotations

import os
import shlex
import shutil
import tomllib
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from . import sources
from .sources import Sources, expand

PACKAGE = Path(__file__).resolve().parent
# What the tool adds to every testbench, and the program of every simulator.
TB_PACKAGE = PACKAGE / "sim/faultgrade_pkg.sv"
DRIVER = PACKAGE / "sim/driver.cpp"


def verilator() -> str:
    return os.environ.get("VERILATOR") or "verilator"


def yosys() -> str:
    return os.environ.get("YOSYS") or "yosys"


def solver() -> str:
    return os.environ.get("SAT_SOLVER") or "yices-sat -m"


def cpus() -> int:
    """The processors this process may use, which can be fewer than there are."""
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 1


@dataclass(frozen=True)
class Unit:
    name: str
    prefixes: tuple[str, ...]


@dataclass(frozen=True)
class Part:
    """One row of the FMEDA workbook: the module instances a part is made of."""
    name: str
    function: str
    prefixes: tuple[str, ...]


@dataclass(frozen=True)
class Rewrite:
    """One textual fix applied to a copy of a source file before synthesis."""
    file: Path
    find: str
    replace: str


@dataclass(frozen=True)
class Source:
    """A row of the sheet Sources: a text, or the commit of a checkout."""
    name: str
    text: str = ""
    git: Path | None = None


@dataclass(frozen=True)
class Fmeda:
    title: str = "design"
    sources: tuple[Source, ...] = ()
    not_covered: tuple[str, ...] = ()
    safe_if: str = ""


@dataclass(frozen=True)
class Config:
    root: Path                 # directory of the configuration file
    build: Path                # where everything generated goes
    flist: Path | None
    design_files: tuple[Path, ...]
    testbench: tuple[Path, ...]
    top: str                   # module of the testbench
    module: str                # module of the design under test
    instance: str              # where that one sits below the testbench
    scope: str                 # every signal below this instance is a fault site
    extra_defines: tuple[str, ...]
    verilator_flags: tuple[str, ...]
    exclude: tuple[str, ...]
    group_signals: int
    units: tuple[Unit, ...]
    hang_factor: float
    monitor_window: tuple[float, float]
    wall_timeout: float
    programs: tuple[Path, ...] = ()  # what `rtl` and `gate` take given no program
    rewrites: tuple[Rewrite, ...] = ()
    gate_group_sites: int = 512  # fault sites per simulator of the gate-level flow
    gate_parts: tuple[Part, ...] = ()
    fmeda: Fmeda = field(default_factory=Fmeda)
    fault_list: Path | None = None   # the project's own list of the faults that count
    tests: Path | None = None        # what the numbers of the tests stand for
    path: Path | None = None         # the configuration file itself

    @cached_property
    def design(self) -> Sources:
        """Everything the design is read from: the file list, then `files`."""
        src = sources.read(self.flist) if self.flist else Sources()
        src.files = list(dict.fromkeys([*src.files, *self.design_files]))
        src.defines = list(dict.fromkeys([*src.defines, *self.extra_defines]))
        return src

    @property
    def testbench_files(self) -> list[Path]:
        return [TB_PACKAGE, *self.testbench]

    @property
    def faults_dir(self) -> Path:
        return self.build / "faults"

    @property
    def sim_dir(self) -> Path:
        return self.build / "sim"

    def unit_of(self, path: str) -> str:
        for unit in self.units:
            if any(path.startswith(p) for p in unit.prefixes):
                return unit.name
        return "other"


_FIELDS = {
    "design": {"flist", "files", "testbench", "top", "module", "instance", "scope", "defines",
               "verilator_flags", "rewrite"},
    "faults": {"exclude", "group_signals", "unit", "list"},
    "gate": {"group_sites", "part"},
    "campaign": {"programs", "tests", "hang_factor", "wall_timeout", "monitor_window"},
    "fmeda": {"title", "source", "not_covered", "safe_if"},
}


def load(path: Path, build: Path | None = None, defines: list[str] | None = None) -> Config:
    path = path.resolve()
    root = path.parent
    if not path.is_file():
        raise RuntimeError(f"no configuration at {path}; name one with -c")
    with open(path, "rb") as f:
        try:
            raw = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise RuntimeError(f"{path}: {e}") from None
    # A misspelt field would otherwise be a default nobody asked for.
    for section, fields in raw.items():
        unknown = ([f"[{section}]"] if section not in _FIELDS else
                   [f"{k} in [{section}]" for k in fields if k not in _FIELDS[section]])
        if unknown:
            raise RuntimeError(f"{path}: unknown {', '.join(unknown)}; see doc/config.md")

    def text(value: str) -> str:
        return expand(value, str(path))

    def file(name: str) -> Path:
        return Path(os.path.normpath(root / text(name)))

    design, faults, gate, campaign, fmeda = (raw.get(s, {}) for s in _FIELDS)
    for name in ("testbench", "top", "module", "instance"):
        if not design.get(name):
            raise RuntimeError(f"{path}: [design] has no `{name}`")
    if not design.get("files") and not design.get("flist"):
        raise RuntimeError(f"{path}: [design] has neither `files` nor `flist`")
    return Config(
        path=path,
        root=root,
        build=Path(build or root / "build").resolve(),
        flist=file(design["flist"]) if "flist" in design else None,
        design_files=tuple(file(f) for f in design.get("files", [])),
        testbench=tuple(file(t) for t in design["testbench"]),
        top=design["top"],
        module=design["module"],
        instance=design["instance"],
        scope=design.get("scope", design["instance"]),
        extra_defines=(*(text(d) for d in design.get("defines", [])), *(defines or [])),
        verilator_flags=tuple(text(f) for f in design.get("verilator_flags", [])),
        rewrites=tuple(Rewrite(file(r["file"]), r["find"], r["replace"])
                       for r in design.get("rewrite", [])),
        exclude=tuple(faults.get("exclude", [])),
        fault_list=file(faults["list"]) if "list" in faults else None,
        group_signals=int(faults.get("group_signals", 50)),
        units=tuple(Unit(u["name"], tuple(u["prefix"])) for u in faults.get("unit", [])),
        hang_factor=float(campaign.get("hang_factor", 2.0)),
        monitor_window=tuple(float(x) for x in campaign.get("monitor_window", [0.5, 1.5])),
        wall_timeout=float(campaign.get("wall_timeout", 120)),
        programs=tuple(file(p) for p in campaign.get("programs", [])),
        tests=file(campaign["tests"]) if "tests" in campaign else None,
        gate_group_sites=int(gate.get("group_sites", 512)),
        gate_parts=tuple(Part(p["name"], p["function"], tuple(p["prefix"]))
                         for p in gate.get("part", [])),
        fmeda=Fmeda(
            title=text(fmeda.get("title", design["module"])),
            sources=tuple(Source(s["name"], text(s.get("text", "")),
                                 file(s["git"]) if "git" in s else None)
                          for s in fmeda.get("source", [])),
            not_covered=tuple(fmeda.get("not_covered", [])),
            safe_if=fmeda.get("safe_if", "")),
    )


def find_solver() -> list[str]:
    """The solver's command line; the program is on the PATH or next to Yosys."""
    words = shlex.split(solver())
    found = shutil.which(words[0])
    if not found and (exe := shutil.which(yosys())):
        found = shutil.which(words[0], path=str(Path(exe).resolve().parent))
    if not found:
        raise RuntimeError(f"cannot find the solver '{words[0]}'. The analysis needs a SAT "
                           f"solver that takes a DIMACS file and prints a model (yices-sat of "
                           f"the OSS CAD Suite); set $SAT_SOLVER.")
    return [found, *words[1:]]
