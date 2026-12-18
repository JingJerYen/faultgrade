# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""faultgrade init: the configuration and the testbench it writes."""

import shutil
import tomllib

import pytest

from conftest import EXAMPLE, faultgrade, write

LEAF = """\
module leaf (input logic clk_i, input logic rst_ni, input logic [3:0] d_i,
             output logic [3:0] q_o);
  always_ff @(posedge clk_i or negedge rst_ni) q_o <= !rst_ni ? '0 : d_i;
endmodule
"""


def design(tmp_path, ports: str, body: str = "") -> None:
    write(tmp_path / "rtl/leaf.sv", LEAF)
    write(tmp_path / "rtl/top.sv", f"module top ({ports});\n{body}endmodule\n")


TWO_LEAVES = """\
  leaf u_a (.clk_i, .rst_ni, .d_i, .q_o(q_o[3:0]));
  leaf u_b (.clk_i, .rst_ni, .d_i, .q_o(q_o[7:4]));
"""
PORTS = ("input logic clk_i, input logic rst_ni, input logic [3:0] d_i, "
         "output logic [7:0] q_o")


def init(tmp_path, *args):
    return faultgrade(tmp_path, "init", "--top", "top", "rtl/leaf.sv", "rtl/top.sv", *args)


def test_writes_both_files(tmp_path):
    design(tmp_path, PORTS, TWO_LEAVES)
    r = init(tmp_path)
    assert r.returncode == 0, r.stderr
    assert "clock clk_i, reset rst_ni (active low)" in r.stdout
    assert "Checked: the testbench elaborates" in r.stdout
    cfg = tomllib.loads((tmp_path / "faultgrade.toml").read_text())
    assert cfg["design"]["module"] == "top" and cfg["design"]["top"] == "tb"
    assert cfg["design"]["files"] == ["rtl/leaf.sv", "rtl/top.sv"]
    assert [u["name"] for u in cfg["faults"]["unit"]] == ["a", "b"]
    tb = (tmp_path / "tb/tb.sv").read_text()
    assert "obs_o" in tb and "top u_dut" in tb


def test_will_not_overwrite(tmp_path):
    design(tmp_path, PORTS, TWO_LEAVES)
    assert init(tmp_path).returncode == 0
    r = init(tmp_path)
    assert r.returncode != 0 and "--force" in r.stderr
    assert init(tmp_path, "--force").returncode == 0


def test_active_high_reset_and_another_clock(tmp_path):
    design(tmp_path, "input logic clk_i, input logic clk_slow_i, input logic rst_i, "
                     "input logic clk_en_i, output logic q_o",
           "  always_ff @(posedge clk_i) q_o <= rst_i ? 1'b0 : clk_en_i;\n")
    r = init(tmp_path)
    assert r.returncode == 0, r.stderr
    assert "reset rst_i (active high)" in r.stdout
    assert "clk_slow_i is another clock" in r.stdout
    assert "clk_en_i" not in r.stdout


def test_no_reset(tmp_path):
    design(tmp_path, "input logic clk_i, input logic rst_ni, output logic q_o",
           "  always_ff @(posedge clk_i) q_o <= rst_ni;\n")
    r = init(tmp_path, "--reset", "none")
    assert r.returncode == 0, r.stderr
    assert "no reset" in r.stdout


def test_generate_loop_units(tmp_path):
    design(tmp_path, PORTS, """\
  for (genvar i = 0; i < 2; i++) begin : g
    leaf u_leaf (.clk_i, .rst_ni, .d_i, .q_o(q_o[i*4 +: 4]));
  end
""")
    r = init(tmp_path)
    assert r.returncode == 0, r.stderr
    cfg = tomllib.loads((tmp_path / "faultgrade.toml").read_text())
    assert [u["name"] for u in cfg["faults"]["unit"]] == ["leaf0", "leaf1"]


def test_design_named_tb(tmp_path):
    write(tmp_path / "rtl/tb.sv", "module tb (input logic clk_i, output logic q_o);\n"
                                  "  always_ff @(posedge clk_i) q_o <= ~q_o;\nendmodule\n")
    r = faultgrade(tmp_path, "init", "--top", "tb", "rtl/tb.sv")
    assert r.returncode == 0, r.stderr
    cfg = tomllib.loads((tmp_path / "faultgrade.toml").read_text())
    assert cfg["design"]["top"] == "faultgrade_tb"


def test_file_list(tmp_path):
    design(tmp_path, PORTS, TWO_LEAVES)
    write(tmp_path / "files.f", "rtl/leaf.sv\nrtl/top.sv\n")
    r = faultgrade(tmp_path, "init", "--top", "top", "-f", "files.f")
    assert r.returncode == 0, r.stderr
    assert tomllib.loads((tmp_path / "faultgrade.toml").read_text())["design"]["flist"] \
        == "files.f"


def test_the_example(tmp_path):
    """The example's design, as a newcomer would start it."""
    shutil.copytree(EXAMPLE / "rtl", tmp_path / "rtl")
    files = sorted(str(p.relative_to(tmp_path)) for p in (tmp_path / "rtl").glob("*.sv"))
    r = faultgrade(tmp_path, "init", "--top", "dut", *files)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("ports,body,error", [
    ("input logic clk_i, inout wire io", "", "inout"),
    ("input logic clk_i, input logic a_i", "", "no outputs"),
    ("input logic a_i, output logic q_o", "  assign q_o = a_i;\n", "which input of top is the clock"),
])
def test_errors(tmp_path, ports, body, error):
    design(tmp_path, ports, body)
    r = init(tmp_path)
    assert r.returncode != 0 and error in r.stderr and "Traceback" not in r.stderr


def test_bad_clock_option(tmp_path):
    design(tmp_path, PORTS, TWO_LEAVES)
    r = init(tmp_path, "--clock", "nope")
    assert r.returncode != 0 and "--clock nope: the design has no such port" in r.stderr


def test_wrong_top_says_which(tmp_path):
    design(tmp_path, PORTS, TWO_LEAVES)
    r = faultgrade(tmp_path, "init", "--top", "tb", "rtl/leaf.sv", "rtl/top.sv")
    assert r.returncode != 0
    assert "faultgrade init --top top rtl/leaf.sv rtl/top.sv" in r.stderr
