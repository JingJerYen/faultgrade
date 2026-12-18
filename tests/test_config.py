# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0

import pytest

from conftest import MINIMAL, write
from faultgrade import config


def test_minimal(minimal):
    cfg = config.load(minimal)
    assert cfg.top == "tb" and cfg.module == "top" and cfg.scope == "u_dut"
    assert cfg.build == minimal.parent / "build"
    assert cfg.group_signals == 50 and cfg.gate_group_sites == 512
    assert cfg.programs == ()


def test_paths_are_relative_to_the_file(minimal):
    cfg = config.load(minimal)
    assert cfg.design_files == (minimal.parent / "rtl/top.sv",)
    assert cfg.testbench == (minimal.parent / "tb/tb.sv",)


def test_unknown_field(minimal):
    write(minimal, MINIMAL.replace('module = "top"', 'module = "top"\nmodul = "x"'))
    with pytest.raises(RuntimeError, match="unknown modul in \\[design\\]"):
        config.load(minimal)


def test_unknown_section(minimal):
    write(minimal, MINIMAL + "[fault]\n")
    with pytest.raises(RuntimeError, match="unknown \\[fault\\]"):
        config.load(minimal)


def test_missing_field(minimal):
    write(minimal, MINIMAL.replace('top = "tb"\n', ""))
    with pytest.raises(RuntimeError, match="has no `top`"):
        config.load(minimal)


def test_no_sources(minimal):
    write(minimal, MINIMAL.replace('files = ["rtl/top.sv"]\n', ""))
    with pytest.raises(RuntimeError, match="neither `files` nor `flist`"):
        config.load(minimal)


def test_environment_variable(minimal, monkeypatch):
    monkeypatch.setenv("FG_TEST_DIR", "rtl")
    write(minimal, MINIMAL.replace('"rtl/top.sv"', '"${FG_TEST_DIR}/top.sv"'))
    assert config.load(minimal).design_files == (minimal.parent / "rtl/top.sv",)


def test_environment_variable_not_set(minimal, monkeypatch):
    monkeypatch.delenv("FG_TEST_NOPE", raising=False)
    write(minimal, MINIMAL.replace('"rtl/top.sv"', '"${FG_TEST_NOPE}/top.sv"'))
    with pytest.raises(RuntimeError, match="FG_TEST_NOPE"):
        config.load(minimal)


def test_programs_and_groups(minimal):
    write(minimal, MINIMAL + "[faults]\ngroup_signals = 7\n"
                             '[campaign]\nprograms = ["a.hex", "sub/b.hex"]\n')
    cfg = config.load(minimal)
    assert cfg.group_signals == 7
    assert cfg.programs == (minimal.parent / "a.hex", minimal.parent / "sub/b.hex")


def test_unit_of(minimal):
    write(minimal, MINIMAL + '[[faults.unit]]\nname = "alu"\nprefix = ["u_dut.u_alu."]\n'
                             '[[faults.unit]]\nname = "core"\nprefix = ["u_dut."]\n')
    cfg = config.load(minimal)
    assert cfg.unit_of("u_dut.u_alu.x") == "alu"
    assert cfg.unit_of("u_dut.y") == "core"
    assert cfg.unit_of("other.z") == "other"


def test_defines_from_the_command_line(minimal):
    write(minimal, MINIMAL + 'defines = ["A=1"]\n'.join(["", ""]))
    cfg = config.load(minimal, defines=["B"])
    assert "B" in cfg.design.defines
