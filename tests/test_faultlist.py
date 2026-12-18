# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""A fault list of the project's own: reading it, and matching it."""

import pytest

from conftest import MINIMAL, write
from faultgrade import config, faultlist
from faultgrade.enumerate import Signal


def sig(path, width=4, status="ok"):
    return Signal(path=path, module="m", var=path.rsplit(".", 1)[-1].split("[")[0], width=width,
                  kind="var", type="logic", unit="", status=status)


SIGNALS = [sig("u_dut.a"), sig("u_dut.u_alu.x"), sig("u_dut.u_alu.y", 1),
           sig("u_dut.mem[3]", 8), sig("u_dut.mem[30]", 8), sig("u_dut.junk", status="excluded"),
           sig("u_dut.s", 0, "skipped:type")]


def rows(tmp_path, text):
    return faultlist.read(write(tmp_path / "list.csv", text))


def pick(tmp_path, text):
    return faultlist.select(rows(tmp_path, text), SIGNALS, tmp_path / "list.csv")


def test_columns_comments_and_more_columns(tmp_path):
    r = rows(tmp_path, "# chosen by hand\nsignal,bit,sa,outcome\nu_dut.a,2,1,missed\n\n"
                       "u_dut.u_alu.*,,\n  # another\n")
    assert [(x.line, x.signal, x.bit, x.sa) for x in r] == \
        [(3, "u_dut.a", 2, 1), (5, "u_dut.u_alu.*", None, None)]


def test_only_the_signal_column(tmp_path):
    assert pick(tmp_path, "signal\nu_dut.u_alu.y\n") == {"u_dut.u_alu.y": {(0, 0), (0, 1)}}


@pytest.mark.parametrize("text,error", [
    ("bit,sa\n1,0\n", "has to name the columns"),
    ("signal,bit\nu_dut.a,x\n", "bit is 'x'"),
    ("signal,sa\nu_dut.a,2\n", "sa is '2'"),
    ("signal\n,\n", "no signal"),
    ("signal,bit,sa\n", "has no rows"),
    ("# nothing\n", "empty"),
])
def test_bad_file(tmp_path, text, error):
    with pytest.raises(RuntimeError, match=error):
        rows(tmp_path, text)


def test_missing_file(tmp_path):
    with pytest.raises(RuntimeError, match="there is no fault list"):
        faultlist.read(tmp_path / "nope.csv")


def test_bit_and_sa(tmp_path):
    assert pick(tmp_path, "signal,bit,sa\nu_dut.a,2,1\nu_dut.a,3,\n") == \
        {"u_dut.a": {(2, 1), (3, 0), (3, 1)}}


def test_a_fault_in_two_rows_counts_once(tmp_path):
    got = pick(tmp_path, "signal,bit,sa\nu_dut.a,,\nu_dut.a,1,0\n")
    assert len(got["u_dut.a"]) == 8


def test_star_crosses_scopes_and_keeps_the_design_order(tmp_path):
    got = pick(tmp_path, "signal\nu_dut.u_alu.*\nu_dut.a\n")
    assert list(got) == ["u_dut.a", "u_dut.u_alu.x", "u_dut.u_alu.y"]


def test_brackets_are_an_index(tmp_path):
    assert list(pick(tmp_path, "signal\nu_dut.mem[3]\n")) == ["u_dut.mem[3]"]
    assert list(pick(tmp_path, "signal\nu_dut.mem[?]\n")) == ["u_dut.mem[3]"]
    assert list(pick(tmp_path, "signal\nu_dut.mem[*]\n")) == ["u_dut.mem[3]", "u_dut.mem[30]"]


def test_a_pattern_takes_the_signals_that_can_be_had(tmp_path):
    # u_dut.* matches the excluded and the skipped as well: they are left out.
    got = pick(tmp_path, "signal\nu_dut.*\n")
    assert "u_dut.junk" not in got and "u_dut.s" not in got and len(got) == 5


@pytest.mark.parametrize("row,why", [
    ("u_dut.nope,,", "no such signal"),
    ("u_dut.a,4,", "no bit 4; it has 4"),
    ("u_dut.junk,,", "left out by `exclude`"),
    ("u_dut.s,,", "cannot be forced (type)"),
])
def test_a_row_that_matches_nothing(tmp_path, row, why):
    with pytest.raises(RuntimeError, match="rows that match no fault") as e:
        pick(tmp_path, f"signal,bit,sa\nu_dut.a,,\n{row}\n")
    assert f"line 3: {row.split(',')[0]}: {why}" in str(e.value)


def test_instance_rows(tmp_path):
    r = rows(tmp_path, "signal\nu_dut.u_alu.*\nu_dut.*\nu_dut.u_*.*\nu_dut.a\nother.*\n")
    assert [x.instance("u_dut") for x in r] == ["u_alu", "", None, None, None]


def test_apply(minimal):
    write(minimal.parent / "picked.csv", "signal,bit\nu_dut.a,0\n")
    write(minimal, MINIMAL + '[faults]\nlist = "picked.csv"\n')
    cfg = config.load(minimal)
    cfg.faults_dir.mkdir(parents=True)
    kept, picked, info = faultlist.apply(cfg, SIGNALS)
    assert [s.path for s in kept] == ["u_dut.a"]
    assert info == {"file": "picked.csv", "faults": 2, "all": 2 * (4 + 4 + 1 + 8 + 8)}
    assert faultlist.chosen(cfg) == {("u_dut.a", 0, 0), ("u_dut.a", 0, 1)}
    # Without a list, the one of before is gone.
    write(minimal, MINIMAL)
    cfg = config.load(minimal)
    kept, picked, info = faultlist.apply(cfg, SIGNALS)
    assert kept == SIGNALS and picked is None and info is None
    assert faultlist.chosen(cfg) is None
