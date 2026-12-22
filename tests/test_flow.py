# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""The RTL flow on the example, with Verilator.

The report and the outcome of every fault are compared with tests/expected/.
After a change that is meant to change them, write them again with

    FG_UPDATE_EXPECTED=1 python3 -m pytest tests/test_flow.py

and look at the difference before committing it.
"""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
from pathlib import Path

import pytest

from conftest import EXAMPLE, example_copy, faultgrade, has_verilator, write

pytestmark = [pytest.mark.sim,
              pytest.mark.skipif(not has_verilator(), reason="needs Verilator")]

EXPECTED = Path(__file__).parent / "expected"
COVERAGE = "94.89 %: 835 of 880 faults detected"


def run(cwd: Path, *args: str, yosys: bool = False) -> str:
    r = faultgrade(cwd, *args, yosys=yosys)
    assert r.returncode == 0, f"faultgrade {' '.join(args)}:\n{r.stdout}\n{r.stderr}"
    assert "Traceback" not in r.stderr
    return r.stdout


def steps(out: str) -> dict[str, str]:
    """`3. Simulators ...... what it did` as {"Simulators": "what it did"}."""
    return {m[1].strip(): m[2] for m in re.finditer(r"^\s*[\d.]+ (.+?) \.{3,} (.*)$", out, re.M)}


def outcomes(cwd: Path, flow: str = "rtl", missed_only: bool = False) -> str:
    """signal,bit,sa,outcome of every fault, or of those not detected, from
    the report's CSV."""
    run(cwd, flow, "report", "--csv", "faults.csv", yosys=flow == "gate")
    rows = csv.DictReader(open(cwd / "faults.csv"))
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["signal", "bit", "sa", "outcome"])
    for r in rows:
        if not (missed_only and r["outcome"].startswith("detected")):
            w.writerow([r["signal"], r["bit"], r["sa"], r["outcome"]])
    return out.getvalue()


def same_as_expected(text: str, name: str) -> None:
    path = EXPECTED / name
    if os.environ.get("FG_UPDATE_EXPECTED"):
        path.write_text(text)
    assert text == path.read_text(), f"differs from tests/expected/{name}"


@pytest.fixture(scope="module")
def done(tmp_path_factory):
    """The example after the whole RTL flow, and what it printed."""
    d = example_copy(tmp_path_factory.mktemp("example"))
    return d, run(d, "rtl")


@pytest.fixture
def example(tmp_path):
    return example_copy(tmp_path)


def test_whole_flow(done):
    d, out = done
    s = steps(out)
    assert s["Fault list"].startswith("880 faults, 4 groups")
    assert s["Waive analysis"].startswith("skipped: Yosys not found")
    assert s["Fault-free check"] == "4 of 4 fault simulators identical to the golden run"
    assert s["Coverage selftest"] == COVERAGE
    assert "Full report: faultgrade rtl report" in out
    assert (d / "build/faultgrade.log").read_text().count(COVERAGE) == 1


def test_report(done):
    same_as_expected(run(done[0], "rtl", "report"), "rtl_report.txt")


def test_every_outcome(done):
    same_as_expected(outcomes(done[0]), "rtl_outcomes.csv")


def test_names_after_the_campaign(done):
    """Names given to the tests later change the report and nothing else."""
    d, _ = done
    toml = d / "faultgrade.toml"
    before = toml.read_text()
    write(d / "tests.csv", "id,name,group\n1,add,alu\n2,logic,alu\n3,mul,\n")
    toml.write_text(before.replace("[campaign]\n", '[campaign]\ntests = "tests.csv"\n'))
    try:
        assert "Tests:        alu: 588   mul: 247\n" in run(d, "rtl", "report", "--csv", "named.csv")
        assert {r["test"] for r in csv.DictReader(open(d / "named.csv"))} >= {"add", "logic", "mul"}
        assert steps(run(d, "rtl"))["Fault runs"].startswith("all 880 faults have a result")
    finally:
        toml.write_text(before)


def test_again_does_nothing(done):
    d, _ = done
    s = steps(run(d, "rtl"))
    assert s["Fault list"].endswith("up to date")
    assert s["Simulators"].endswith("up to date")
    assert s["Fault runs"].startswith("all 880 faults have a result")
    assert s["Coverage selftest"] == COVERAGE


def test_status(done):
    out = run(done[0], "status")
    assert "complete: 880 faults" in out
    # The gate-level flow is shown once it has begun.
    assert "Gate-level flow" not in out
    assert out.endswith("Next: faultgrade rtl report\n")


def test_a_change_of_the_rtl(example):
    run(example, "rtl")
    calc = example / "rtl/calc.sv"
    calc.write_text(calc.read_text() + "// changed\n")
    assert "Next: faultgrade rtl" in run(example, "status")
    s = steps(run(example, "rtl"))
    assert s["Fault list"].startswith("880 faults, 4 groups; made")
    assert "built" in s["Simulators"]
    assert s["Fault runs"].startswith("880 of 880 faults to run")
    assert s["Coverage selftest"] == COVERAGE


def test_a_stopped_campaign_goes_on(example):
    # One group, a few faults of it: then the rest.
    run(example, "rtl", "faults")
    run(example, "rtl", "build")
    run(example, "rtl", "campaign", "--group", "c01", "--limit", "5")
    s = steps(run(example, "rtl"))
    assert s["Fault runs"].startswith("875 of 880 faults to run")
    assert s["Coverage selftest"] == COVERAGE
    assert outcomes(example) == (EXPECTED / "rtl_outcomes.csv").read_text()


def test_other_groups(example):
    run(example, "rtl")
    toml = example / "faultgrade.toml"
    toml.write_text(toml.read_text().replace("group_signals = 12", "group_signals = 5"))
    s = steps(run(example, "rtl"))
    assert re.match(r"880 faults, \d+ groups; made", s["Fault list"])
    assert s["Coverage selftest"] == COVERAGE
    assert outcomes(example) == (EXPECTED / "rtl_outcomes.csv").read_text()


def test_units_renamed_after_the_campaign(example):
    run(example, "rtl")
    toml = example / "faultgrade.toml"
    toml.write_text(toml.read_text().replace('name = "multiplier"', 'name = "mul"'))
    s = steps(run(example, "rtl"))
    assert s["Simulators"].endswith("up to date")
    assert s["Fault runs"].startswith("all 880 faults have a result")
    report = run(example, "rtl", "report")
    assert re.search(r"^mul\s+212\s+208\s", report, re.M)
    assert "multiplier" not in report


def test_two_programs(example):
    run(example, "rtl")
    shutil.copy(example / "build/selftest.hex", example / "build/second.hex")
    out = run(example, "rtl", "build/second.hex")
    assert steps(out)["Coverage second"] == COVERAGE
    assert (example / "build/campaign/second/results.db").exists()


def test_no_program_given_where_one_is_needed(example):
    toml = example / "faultgrade.toml"
    toml.write_text(re.sub(r"^programs = .*$", "", toml.read_text(), flags=re.M))
    r = faultgrade(example, "rtl")
    assert r.returncode != 0 and "Traceback" not in r.stderr
    assert "faultgrade rtl [program]" in r.stderr
    # The steps before the campaign were done all the same.
    assert (example / "build/sim").is_dir()
    assert "no program" in (example / "build/faultgrade.log").read_text()


def test_a_testbench_with_its_test_in_itself(example):
    toml = example / "faultgrade.toml"
    toml.write_text(re.sub(r"^programs = .*$", "", toml.read_text(), flags=re.M))
    tb = example / "tb/tb.sv"
    text = tb.read_text()
    text = re.sub(r'if \(!\$value\$plusargs\("program=%s", file\)\) \$fatal\(1, "no \+program="\);\n'
                  r'\s*\$readmemh\(file, program_mem\);',
                  '$readmemh("build/selftest.hex", program_mem);', text)
    assert "plusargs" not in text
    tb.write_text(text)
    s = steps(run(example, "rtl"))
    assert s["Campaign selftest"] == "no program"
    assert s["Coverage selftest"] == COVERAGE


def test_init_then_the_whole_flow(tmp_path):
    """What init writes runs through the flow as it is."""
    shutil.copytree(EXAMPLE / "rtl", tmp_path / "rtl")
    files = sorted(str(p.relative_to(tmp_path)) for p in (tmp_path / "rtl").glob("*.sv"))
    run(tmp_path, "init", "--top", "dut", *files)
    s = steps(run(tmp_path, "rtl"))
    assert s["Golden run"].startswith("PASS in")
    assert re.match(r"[\d.]+ %: \d+ of \d+ faults detected", s["Coverage selftest"])


SAFETY = """\
signal,bit,sa
u_dut.u_calc.mul_busy_q,,
u_dut.u_calc.regs_q[3],7,1
u_dut.u_calc.u_alu.*,,
"""


def with_list(d: Path, text: str, name: str = "safety.csv") -> None:
    write(d / name, text)
    toml = d / "faultgrade.toml"
    toml.write_text(toml.read_text().replace("group_signals = 12",
                                             f'group_signals = 12\nlist = "{name}"'))


def test_a_list_of_your_own(example):
    with_list(example, SAFETY)
    s = steps(run(example, "rtl"))
    assert s["Fault list"].startswith("141 of 880 faults, in safety.csv; 1 group")
    assert s["Fault runs"].startswith("141 of 141 faults to run")
    report = run(example, "rtl", "report")
    assert "Fault list: safety.csv, 141 of 880 faults" in report
    # The same outcomes as in the campaign of every fault.
    every = set((EXPECTED / "rtl_outcomes.csv").read_text().splitlines()[1:])
    listed = outcomes(example).splitlines()[1:]
    assert len(listed) == 141 and set(listed) <= every
    # Another list: the fault list and the campaign are made again.
    write(example / "safety.csv", "signal\nu_dut.u_calc.mul_busy_q\n")
    s = steps(run(example, "rtl"))
    assert s["Fault list"].startswith("2 of 880 faults, in safety.csv; 1 group; made")
    assert s["Fault runs"].startswith("2 of 2 faults to run")


def test_the_missed_faults_again(done, tmp_path):
    """The CSV of a report, with the detected ones taken out, as the list."""
    d = example_copy(tmp_path)
    run(done[0], "rtl", "report", "--csv", "all.csv")
    rows = (done[0] / "all.csv").read_text().splitlines()
    missed = [rows[0]] + [r for r in rows[1:] if ",detected_" not in r]
    with_list(d, "\n".join(missed) + "\n", "missed.csv")
    s = steps(run(d, "rtl"))
    assert s["Fault list"].startswith("45 of 880 faults, in missed.csv")
    assert s["Coverage selftest"] == "0.00 %: 0 of 45 faults detected"


def test_a_row_that_matches_nothing(example):
    with_list(example, SAFETY + "u_dut.u_calc.nope,,\n")
    r = faultgrade(example, "rtl")
    assert r.returncode != 0 and "Traceback" not in r.stderr
    assert "line 5: u_dut.u_calc.nope: no such signal" in r.stderr
