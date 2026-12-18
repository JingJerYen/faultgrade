# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""With Yosys: the analysis of faults without effect, and the gate-level flow,
on the example.

The netlist, and so the cells and their names, depends on the version of
Yosys: tests/expected/gate_* were made with the OSS CAD Suite of the date in
.github/workflows/tests.yml, the one docker/Dockerfile has. With another one
these tests can differ without anything being wrong.
"""

from __future__ import annotations

import re

import pytest

from conftest import example_copy, has_verilator, has_yosys
from test_flow import EXPECTED, outcomes, run, same_as_expected, steps

pytestmark = [pytest.mark.gate,
              pytest.mark.skipif(not has_verilator(), reason="needs Verilator"),
              pytest.mark.skipif(bool(has_yosys()), reason=f"needs Yosys: {has_yosys()}")]

RTL = "98.47 %: 835 of 848 faults detected (880 in all, 32 waived)"
GATE = "86.31 %: 5565 of 6448 faults detected (6478 in all, 30 waived)"


@pytest.fixture(scope="module")
def done(tmp_path_factory):
    """The example after both flows, and what they printed."""
    d = example_copy(tmp_path_factory.mktemp("example"))
    return d, run(d, "rtl", yosys=True), run(d, "gate", yosys=True)


def test_rtl_with_the_analysis(done):
    d, rtl, _ = done
    s = steps(rtl)
    assert s["Waive analysis"].startswith("32 faults without effect")
    assert s["Coverage selftest"] == RTL
    same_as_expected(run(d, "rtl", "report", yosys=True), "rtl_report_waived.txt")


def test_gate_flow(done):
    d, _, gate = done
    s = steps(gate)
    assert s["Fault list"].startswith("6478 faults, 7 groups")
    assert s["Netlist against the RTL"] == "identical on build/selftest.hex"
    assert s["Fault-free check"] == "7 of 7 fault simulators identical to the golden run"
    assert s["Coverage selftest"] == GATE
    assert "Full report: faultgrade gate report" in gate


def test_gate_report(done):
    d = done[0]
    same_as_expected(run(d, "gate", "report", yosys=True), "gate_report.txt")


def test_gate_missed(done):
    # The faults not detected; every other one was.
    same_as_expected(outcomes(done[0], "gate", missed_only=True), "gate_missed.csv")


def test_fmeda(done):
    d, _, gate = done
    pytest.importorskip("openpyxl")
    assert steps(gate)["FMEDA workbook"] == "build/gate/fmeda"
    assert (d / "build/gate/fmeda/selftest-fmeda.xlsx").stat().st_size > 0
    same_as_expected((d / "build/gate/fmeda/selftest-fmeda.csv").read_text(), "gate_fmeda.csv")


def test_gate_again_does_nothing(done):
    d = done[0]
    s = steps(run(d, "gate", yosys=True))
    assert s["Netlist"] == "up to date"
    assert s["Simulators"].endswith("up to date")
    assert s["Fault runs"].startswith("all 6478 faults have a result")
    assert s["Coverage selftest"] == GATE


def test_status(done):
    out = run(done[0], "status", yosys=True)
    assert "Gate-level flow" in out
    assert out.endswith("Next: faultgrade rtl report, faultgrade gate report\n")


def test_a_list_of_your_own(tmp_path):
    """The cells that make the signals of the list, and those of an instance."""
    from test_flow import SAFETY, with_list
    d = example_copy(tmp_path)
    with_list(d, SAFETY)
    s = steps(run(d, "gate", yosys=True))
    assert s["Fault list"].endswith("of 6478 faults, in safety.csv; 3 groups")
    cells = (d / "build/gate/faults/from-list.csv").read_text().splitlines()
    assert "u_dut.u_calc.mul_busy_q,0,6,19" in cells
    report = run(d, "gate", "report", yosys=True)
    assert re.search(r"^alu\s+2588\s", report, re.M)   # every pin of the ALU
    # The faults it misses are those the campaign of every fault misses, of these pins.
    pins = {r.split(",")[0] for r in (d / "build/gate/faults/sites.csv").read_text()
            .splitlines()[1:]}
    every = [r for r in (EXPECTED / "gate_missed.csv").read_text().splitlines()[1:]
             if r.split(",")[0] in pins]
    assert outcomes(d, "gate", missed_only=True).splitlines()[1:] == every
    # The workbook says where its faults come from.
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.load_workbook(d / "build/gate/fmeda/selftest-fmeda.xlsx")
    texts = [c for ws in book for row in ws.iter_rows(values_only=True) for c in row
             if isinstance(c, str)]
    assert any("the cells that make the signals of safety.csv" in t for t in texts)
