# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""A fault list of the project's own: which RTL faults count.

`list` in [faults] names a CSV file with the column `signal`, and optionally
`bit` and `sa`; doc/fault-list.md has the rules. The rows are matched against
the signals the design has, and every row has to match: a row that matches
nothing is an error, never left out quietly.

What is chosen is written to <build>/faults/list.csv, one fault a row, for the
steps after the fault list.
"""

from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .enumerate import Signal

CHOSEN = "list.csv"


@dataclass
class Row:
    line: int
    signal: str
    bit: int | None
    sa: int | None
    pattern: re.Pattern

    def instance(self, dut: str) -> str | None:
        """For a row `<instance>.*`: the instance below the design, "" for the
        design itself. None for any other row."""
        if not self.signal.endswith(".*") or set("*?") & set(self.signal[:-2]):
            return None
        path = self.signal[:-2]
        if path == dut:
            return ""
        return path[len(dut) + 1:] if path.startswith(dut + ".") else None


def _pattern(text: str) -> re.Pattern:
    """`*` and `?` are patterns; anything else, brackets too, is itself."""
    return re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c)
                              for c in text) + r"\Z")


def read(path: Path) -> list[Row]:
    shown = os.path.relpath(path)
    try:
        text = path.read_text()
    except OSError:
        raise RuntimeError(f"there is no fault list {shown}, which `list` in [faults] "
                           f"names") from None
    lines = [(n, line) for n, line in enumerate(text.splitlines(), 1)
             if line.strip() and not line.lstrip().startswith("#")]
    if not lines:
        raise RuntimeError(f"{shown}: the fault list is empty")
    reader = csv.reader(line for _, line in lines)
    header = [h.strip() for h in next(reader)]
    if "signal" not in header:
        raise RuntimeError(f"{shown}:{lines[0][0]}: the first line has to name the columns, "
                           f"`signal` and optionally `bit` and `sa`")
    col = {h: i for i, h in enumerate(header)}
    rows = []
    for (n, _), fields in zip(lines[1:], reader):
        def field(name: str) -> str:
            i = col.get(name)
            return fields[i].strip() if i is not None and i < len(fields) else ""
        signal, bit, sa = field("signal"), field("bit"), field("sa")
        where = f"{shown}:{n}"
        if not signal:
            raise RuntimeError(f"{where}: no signal")
        if bit and not bit.isdigit():
            raise RuntimeError(f"{where}: bit is '{bit}', not a number")
        if sa not in ("", "0", "1"):
            raise RuntimeError(f"{where}: sa is '{sa}'; it is 0, 1, or empty for both")
        rows.append(Row(n, signal, int(bit) if bit else None, int(sa) if sa else None,
                        _pattern(signal)))
    if not rows:
        raise RuntimeError(f"{shown}: the fault list has no rows")
    return rows


def select(rows: list[Row], signals: list[Signal], path: Path) -> dict[str, set[tuple[int, int]]]:
    """Signal path -> the (bit, sa) of it that the rows choose, in the order of
    `signals`. Raises at the rows that match nothing, with the reason."""
    shown = os.path.relpath(path)
    chosen: dict[str, set[tuple[int, int]]] = {}
    errors = []
    for row in rows:
        hits = [s for s in signals if row.pattern.match(s.path)]
        ok = [s for s in hits if s.status == "ok"]
        if row.bit is not None:
            ok = [s for s in ok if row.bit < s.width]
        if not ok:
            errors.append(f"  line {row.line}: {row.signal}: {_why(row, hits)}")
            continue
        for s in ok:
            bits = range(s.width) if row.bit is None else [row.bit]
            sas = (0, 1) if row.sa is None else (row.sa,)
            chosen.setdefault(s.path, set()).update((b, sa) for b in bits for sa in sas)
    if errors:
        more = f"\n  ... and {len(errors) - 10} more" if len(errors) > 10 else ""
        raise RuntimeError(f"{shown}: rows that match no fault of the design:\n"
                           + "\n".join(errors[:10]) + more)
    order = {s.path: i for i, s in enumerate(signals)}
    return dict(sorted(chosen.items(), key=lambda kv: order[kv[0]]))


def _why(row: Row, hits: list[Signal]) -> str:
    if not hits:
        return "no such signal"
    ok = [s for s in hits if s.status == "ok"]
    if ok:
        widest = max(s.width for s in ok)
        return f"no bit {row.bit}; {'it has' if len(ok) == 1 else 'the widest has'} {widest}"
    status = hits[0].status
    if status == "excluded":
        return "left out by `exclude` in [faults]"
    return f"cannot be forced ({status.split(':', 1)[-1]})"


def write(chosen: dict[str, set[tuple[int, int]]], path: Path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["signal", "bit", "sa"])
        for signal, faults in chosen.items():
            w.writerows((signal, b, sa) for b, sa in sorted(faults))


def chosen(cfg: Config) -> set[tuple[str, int, int]] | None:
    """The faults of the project's list, as the fault list step chose them;
    None without a list."""
    path = cfg.faults_dir / CHOSEN
    if not path.exists():
        return None
    with open(path, newline="") as f:
        return {(r["signal"], int(r["bit"]), int(r["sa"])) for r in csv.DictReader(f)}


def apply(cfg: Config, signals: list[Signal]) -> tuple[list[Signal], dict | None, dict | None]:
    """With a list: the signals it chooses faults of, the faults of each, and
    what the manifest says about the list; the faults are written for the steps
    after. Without one: all signals, and no list left from before."""
    out = cfg.faults_dir / CHOSEN
    if cfg.fault_list is None:
        out.unlink(missing_ok=True)
        return signals, None, None
    picked = select(read(cfg.fault_list), signals, cfg.fault_list)
    write(picked, out)
    total = sum(2 * s.width for s in signals if s.status == "ok")
    info = {"file": os.path.relpath(cfg.fault_list, cfg.root),
            "faults": sum(len(v) for v in picked.values()), "all": total}
    return [s for s in signals if s.path in picked], picked, info


def info(cfg: Config) -> dict | None:
    """What the manifest says about the project's list: its file, the faults
    it chose and those there are in all. None without a list."""
    import json
    path = cfg.faults_dir / "manifest.json"
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f).get("list")
