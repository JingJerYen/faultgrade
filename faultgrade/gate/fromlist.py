# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""The cells of the netlist that the project's RTL fault list stands for.

A bit of a signal of the list stands for the cells that make it: going back
from its net through the cells that drive it, until nets with a name of their
own (ports, registers, other signals). Through a flop the way goes on at its
data and enable inputs; clock, reset and set are not followed. A signal
without a net of its name in the netlist stands for nothing. A row
`<instance>.*` stands for every cell below the instance. doc/fault-list.md
has an example.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field

from .. import faultlist, waive
from ..config import Config
from ..enumerate import enumerate_signals
from ..netlist import Netlist
from .design import Design

# The inputs of a flop or latch that are its next value.
_FOLLOW = {"D", "AD"}
_FLOP_ENABLE = re.compile(r"^\$_(DFFE|SDFFE|SDFFCE|ALDFFE|DFFSRE)_")


@dataclass
class Mapped:
    cells: set[int] = field(default_factory=set)          # indices in Design.cells
    per_bit: list[tuple[str, int, int, int]] = field(default_factory=list)  # signal, bit, cells, pins
    missing: list[str] = field(default_factory=list)      # signals without a net of their name
    signals: int = 0
    instances: int = 0                                    # rows that are an instance


def _follows(typ: str, port: str, storage: bool) -> bool:
    if not storage:
        return True
    return port in _FOLLOW or (port == "E" and bool(_FLOP_ENABLE.match(typ)))


def cells_of(cfg: Config, design: Design, nl: Netlist) -> Mapped:
    """The cells the list stands for; `cfg` is the gate configuration."""
    rows = faultlist.read(cfg.fault_list)
    signals = enumerate_signals(cfg)
    faultlist.select(rows, signals, cfg.fault_list)   # every row has to match
    # A row that is an instance stands for the instance's cells, not for the
    # logic that makes the signals in it, which can be outside it.
    by_signal = [r for r in rows if r.instance(cfg.instance) is None]
    picked = faultlist.select(by_signal, signals, cfg.fault_list) if by_signal else {}
    by_path = {s.path: s for s in signals}

    driver: dict[int, int] = {}
    for ci, cell in enumerate(design.cells):
        for _, output, b in cell.pins:
            if output and isinstance(b, int):
                driver[b] = ci
    named = {b for bits in nl.names.values() for b in bits if isinstance(b, int)}

    def cone(start: int) -> set[int]:
        found: set[int] = set()
        seen, todo = set(), [start]
        while todo:
            b = todo.pop()
            if b in seen:
                continue
            seen.add(b)
            if (b != start and b in named) or b not in driver:
                continue
            ci = driver[b]
            if ci in found:
                continue
            found.add(ci)
            cell = design.cells[ci]
            todo += [x for port, output, x in cell.pins
                     if not output and isinstance(x, int) and _follows(cell.type, port, cell.storage)]
        return found

    out = Mapped(signals=len(picked))
    for path, faults in picked.items():
        bits = waive._bits(nl, cfg, by_path[path])
        if bits is None:
            out.missing.append(path)
            continue
        for bit in sorted({b for b, _ in faults}):
            cells = cone(bits[bit])
            out.cells |= cells
            out.per_bit.append((path, bit, len(cells),
                                sum(len(design.cells[c].pins) for c in cells)))

    for row in rows:
        inst = row.instance(cfg.instance)
        if inst is not None:
            out.instances += 1
            out.cells |= {ci for ci, c in enumerate(design.cells)
                          if not inst or c.instance == inst or c.instance.startswith(inst + ".")}
    return out


def write(mapped: Mapped, path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["signal", "bit", "cells", "pins"])
        w.writerows(mapped.per_bit)
        w.writerows((s, "", "", "") for s in mapped.missing)
