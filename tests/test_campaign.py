# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""How the output of one fault run becomes a result."""

from pathlib import Path

import pytest

from conftest import MINIMAL, write
from faultgrade import campaign, config, db

INJECT = "FG INJECT cycle=12 signal=u_dut.x bit=0 type=1\n"


def end(**fields):
    return "FG END " + " ".join(f"{k}={v}" for k, v in fields.items()) + "\n"


@pytest.mark.parametrize("result,obs,outcome", [
    ("FAIL", "same", db.DETECTED_SIGNATURE),
    ("TRAP", "same", db.DETECTED_TRAP),
    ("TIMEOUT", "same", db.DETECTED_HANG),
    ("PASS", "differs", db.UNDETECTED_OBSERVED),
    ("PASS", "same", db.UNDETECTED_SILENT),
    ("WEIRD", "same", db.ABNORMAL_END),
])
def test_outcome(result, obs, outcome):
    row = campaign.classify(INJECT + end(result=result, cycle=100, obs=obs), None)
    assert row["outcome"] == outcome
    assert row["inject_cycle"] == 12 and row["end_cycle"] == 100


def test_not_injectable():
    row = campaign.classify('FG ABORT reason="no such signal"\n', None)
    assert row == {"outcome": db.NOT_INJECTABLE, "detail": "no such signal"}


def test_never_injected():
    row = campaign.classify(end(result="PASS", cycle=100, obs="same"), None)
    assert row["outcome"] == db.SIM_ERROR and "never injected" in row["detail"]


def test_no_result():
    assert campaign.classify(INJECT, None)["outcome"] == db.SIM_ERROR
    row = campaign.classify(INJECT + end(result="PASS", cycle=1, obs="same"), "timed out")
    assert row == {"outcome": db.SIM_ERROR, "detail": "timed out"}


def test_status_word_as_written():
    row = campaign.classify(INJECT + end(result="FAIL", cycle=9, obs="same", status="0x2"), None)
    assert row["detail"] == "status=0x2"


def test_last_line_counts():
    out = "FG END result=PASS cycle=1\nFG END result=FAIL cycle=2\n"
    assert campaign.parse_line(out, "END") == {"result": "FAIL", "cycle": "2"}
    assert campaign.parse_line(out, "INJECT") is None


def test_program_args():
    assert campaign.program_args(None) == []
    assert campaign.program_args(Path("/a/b.hex")) == ["+program=/a/b.hex"]


def test_reads_program(minimal):
    tb = minimal.parent / "tb/tb.sv"
    assert campaign.reads_program(config.load(minimal)) is None
    write(tb, 'module tb; initial if ($value$plusargs ("program=%s", f)) ; endmodule\n')
    assert campaign.reads_program(config.load(minimal)) == tb


def test_need_program(minimal):
    tb = minimal.parent / "tb/tb.sv"
    cfg = config.load(minimal)
    campaign.need_program(cfg, None, "faultgrade rtl [program]")
    write(tb, 'module tb; initial if ($test$plusargs("program=")) ; endmodule\n')
    with pytest.raises(RuntimeError, match=r"faultgrade rtl \[program\]"):
        campaign.need_program(cfg, None, "faultgrade rtl [program]")
    campaign.need_program(cfg, Path("x.hex"), "faultgrade rtl [program]")


def test_campaign_name():
    assert campaign.which(Path("/elsewhere/stl.hex"), "stl") == "/elsewhere/stl.hex"
    assert campaign.which(Path("/elsewhere/stl.hex"), "other") == "--name other"
    assert campaign.which(None, "mine") == "--name mine"
    assert campaign.which(None, campaign.NO_PROGRAM) == ""
