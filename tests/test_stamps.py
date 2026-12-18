# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

from faultgrade import config, stamps


def test_digest_counts_a_file_by_its_contents(tmp_path):
    f = tmp_path / "a.sv"
    f.write_text("module a; endmodule\n")
    one = stamps.digest(f, 1)
    assert stamps.digest(f, 1) == one
    f.write_text("module a; wire w; endmodule\n")
    assert stamps.digest(f, 1) != one
    assert stamps.digest(f, 2) != stamps.digest(f, 1)


def test_digest_of_a_missing_file(tmp_path):
    assert stamps.digest(tmp_path / "nope") != stamps.digest(str(tmp_path / "nope"))


def test_write_if_changed(tmp_path):
    f = tmp_path / "x.csv"
    assert stamps.write_if_changed(f, "a,b\r\n")
    before = f.stat().st_mtime_ns
    assert not stamps.write_if_changed(f, "a,b\r\n")
    assert f.stat().st_mtime_ns == before
    # Compared as bytes: a line ending is a difference.
    assert stamps.write_if_changed(f, "a,b\n")


def test_record_and_current(minimal):
    cfg = config.load(minimal)
    assert not stamps.current(cfg, "faults", "x")
    stamps.record(cfg, "faults", "x")
    assert stamps.current(cfg, "faults", "x")
    assert not stamps.current(cfg, "faults", "y")
    stamps.forget(cfg, "faults")
    assert not stamps.current(cfg, "faults", "x")


def test_units_change_the_fault_list_and_not_the_waive_list(minimal):
    cfg = config.load(minimal)
    faults, waive = stamps.faults(cfg), stamps.waive(cfg)
    minimal.write_text(minimal.read_text() + '[[faults.unit]]\nname = "a"\nprefix = ["u_dut."]\n')
    cfg = config.load(minimal)
    assert stamps.faults(cfg) != faults
    assert stamps.waive(cfg) == waive


def test_sources_change_both(minimal):
    cfg = config.load(minimal)
    faults, waive = stamps.faults(cfg), stamps.waive(cfg)
    Path(minimal.parent / "rtl/top.sv").write_text("module top; wire w; endmodule\n")
    assert stamps.faults(cfg) != faults
    assert stamps.waive(cfg) != waive


def test_tools_are_not_inputs(minimal, monkeypatch):
    cfg = config.load(minimal)
    before = stamps.waive(cfg), stamps.netlist(cfg)
    monkeypatch.setenv("YOSYS", "/somewhere/else/yosys")
    assert (stamps.waive(cfg), stamps.netlist(cfg)) == before


def test_the_list_counts_by_its_contents(minimal):
    from conftest import MINIMAL, write
    cfg = config.load(minimal)
    without = stamps.faults(cfg)
    write(minimal.parent / "list.csv", "signal\nu_dut.a\n")
    write(minimal, MINIMAL + '[faults]\nlist = "list.csv"\n')
    cfg = config.load(minimal)
    once = stamps.faults(cfg), stamps.waive(cfg)
    assert once[0] != without
    write(minimal.parent / "list.csv", "signal\nu_dut.b\n")
    assert (stamps.faults(cfg), stamps.waive(cfg)) != once
