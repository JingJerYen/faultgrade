# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""The command line: which words are a flow, a step or a program."""

import pytest

from conftest import faultgrade
from faultgrade.__main__ import _whole_flow


@pytest.mark.parametrize("argv,expect", [
    (["rtl"], ["rtl", "run"]),
    (["gate"], ["gate", "run"]),
    (["rtl", "a.hex"], ["rtl", "run", "a.hex"]),
    (["gate", "-j", "8", "a.hex"], ["gate", "run", "-j", "8", "a.hex"]),
    (["rtl", "--name", "x", "-j", "4"], ["rtl", "run", "--name", "x", "-j", "4"]),
    (["-c", "p.toml", "rtl"], ["-c", "p.toml", "rtl", "run"]),
    (["rtl", "build/b"], ["rtl", "run", "build/b"]),
    # A step, help, or a word that is no file: left as they are.
    (["rtl", "report"], ["rtl", "report"]),
    (["gate", "fmeda", "a.hex"], ["gate", "fmeda", "a.hex"]),
    (["gate", "-h"], ["gate", "-h"]),
    (["rtl", "fualts"], ["rtl", "fualts"]),
    (["status"], ["status"]),
    ([], []),
])
def test_whole_flow(argv, expect):
    assert _whole_flow(argv) == expect


def test_overview(tmp_path):
    r = faultgrade(tmp_path)
    assert r.returncode == 0
    assert "faultgrade rtl [program]" in r.stdout and "faultgrade gate [program]" in r.stdout


def test_no_such_command(tmp_path):
    r = faultgrade(tmp_path, "run")
    assert r.returncode == 2
    assert "there is no command 'run'" in r.stderr and "faultgrade rtl [program]" in r.stderr


@pytest.mark.parametrize("flow,step", [("rtl", "waive"), ("gate", "fmeda")])
def test_no_such_step(tmp_path, flow, step):
    r = faultgrade(tmp_path, flow, "fualts")
    assert r.returncode == 2
    assert f"faultgrade {flow}: there is no step 'fualts'" in r.stderr
    assert f"faultgrade {flow} {step}" in r.stderr


def test_no_configuration(tmp_path):
    r = faultgrade(tmp_path, "status")
    assert r.returncode != 0 and "no configuration" in r.stderr
    assert "Traceback" not in r.stderr


def test_the_configuration_named_is_the_one_shown(minimal):
    other = minimal.parent / "other.toml"
    other.write_text(minimal.read_text())
    r = faultgrade(minimal.parent, "-c", "other.toml", "status")
    assert r.stdout.splitlines()[0].endswith("other.toml"), r.stdout + r.stderr

