# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Shared pieces of the tests.

The unit tests need Python and pyslang only. The tests marked `sim` run the
example with Verilator, and are skipped without it; `python3 -m pytest -m "not
sim"` leaves them out.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "example"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


MINIMAL = """\
[design]
files = ["rtl/top.sv"]
testbench = ["tb/tb.sv"]
top = "tb"
module = "top"
instance = "u_dut"
"""


@pytest.fixture
def minimal(tmp_path):
    """A configuration with the fields it needs and nothing else."""
    write(tmp_path / "rtl/top.sv", "module top; endmodule\n")
    write(tmp_path / "tb/tb.sv", "module tb; top u_dut(); endmodule\n")
    return write(tmp_path / "faultgrade.toml", MINIMAL)


def faultgrade(cwd: Path, *args: str, env: dict | None = None,
               yosys: bool = False) -> subprocess.CompletedProcess:
    """faultgrade from this checkout, run in `cwd`. Without Yosys unless
    `yosys`: the analysis of faults without effect is then skipped, and the
    figures do not depend on which Yosys there is."""
    e = {**os.environ, "PYTHONPATH": str(ROOT)}
    if not yosys:
        e["YOSYS"] = "no-yosys-for-the-tests"
    e.update(env or {})
    return subprocess.run([sys.executable, "-m", "faultgrade", *args], cwd=cwd, env=e,
                          capture_output=True, text=True)


def has_verilator() -> bool:
    return shutil.which(os.environ.get("VERILATOR") or "verilator") is not None


def has_yosys() -> str | None:
    """None if Yosys and the solver are there, else what is missing."""
    from faultgrade.flow import _yosys_missing
    return _yosys_missing()


def example_copy(dest: Path) -> Path:
    """The example's sources, configuration and program in `dest`, nothing built."""
    for name in ("rtl", "tb"):
        shutil.copytree(EXAMPLE / name, dest / name)
    for name in ("faultgrade.toml", "selftest.py"):
        shutil.copy(EXAMPLE / name, dest / name)
    (dest / "build").mkdir()
    subprocess.run([sys.executable, "selftest.py", "build/selftest.hex"], cwd=dest, check=True)
    return dest
