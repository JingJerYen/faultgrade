# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Show which tools the flow would use, and whether they will do.

`faultgrade tools` runs this. Every tool is started and, where that says more
than its version, given a small job. The versions are compared with those this
was tested with. Another one is no error, but the netlist it makes may differ,
and the figures with it.

It exits with a failure if the flow at RTL level cannot run. What only
`faultgrade rtl waive`, the gate-level flow or the FMEDA workbook need is reported
and left at that.

A project that needs tools of its own can have them checked in the same table:
it passes main() its checks and the versions it was tested with.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TESTED = {
    "Verilator": "5.052",
    "pyslang": "11.0.0",
    "Yosys": "0.68+138",
    "SAT solver": "2.7.0",
}
MIN_PYTHON = (3, 11)
MIN_VERILATOR = (5, 52)
SECONDS = 60       # for one command


class Problem(Exception):
    pass


def run(*cmd, check=True):
    """The output of a command that, with `check`, has to exit with 0."""
    try:
        done = subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, timeout=SECONDS)
    except OSError:
        raise Problem("cannot run '%s'" % cmd[0])
    except subprocess.TimeoutExpired:
        raise Problem("'%s' gives no answer" % cmd[0])
    if check and done.returncode != 0:
        last = done.stdout.strip().splitlines()[-1:] or ["exit code %d" % done.returncode]
        raise Problem("%s failed: %s" % (Path(str(cmd[0])).name, last[0]))
    return done.stdout


def found(command):
    path = shutil.which(command)
    if not path:
        raise Problem("cannot find '%s'" % command)
    return path


def version(text, pattern=r"\d+(?:\.\d+)+"):
    m = re.search(pattern, text)
    return m.group(0) if m else "?"


# Each check returns the version and where the tool is, or raises Problem.

def check_python(tmp):
    if sys.version_info < MIN_PYTHON:
        raise Problem("%s is %d.%d, the flow needs %d.%d or later"
                      % ((sys.executable,) + sys.version_info[:2] + MIN_PYTHON))
    return "%d.%d.%d" % sys.version_info[:3], sys.executable


def check_pyslang(tmp):
    try:
        import pyslang
    except ImportError as e:
        raise Problem("cannot be imported (%s); pip install pyslang" % e)
    from importlib import metadata
    return metadata.version("pyslang"), str(Path(pyslang.__file__).parent)


def check_openpyxl(tmp):
    try:
        import openpyxl
    except ImportError as e:
        raise Problem("cannot be imported (%s); pip install openpyxl" % e)
    return openpyxl.__version__, str(Path(openpyxl.__file__).parent)


def check_verilator(tmp):
    path = found(os.environ.get("VERILATOR") or "verilator")
    have = version(run(path, "--version"))
    if tuple(int(n) for n in have.split(".")[:2]) < MIN_VERILATOR:
        raise Problem("%s is %s, the flow needs %d.%03d or later"
                      % ((path, have) + MIN_VERILATOR))
    return have, path


def check_cxx(tmp):
    # Verilator's makefile names the compiler it was installed with, and the
    # cache it puts in front of it, if any.
    verilator = found(os.environ.get("VERILATOR") or "verilator")
    root = run(verilator, "--getenv", "VERILATOR_ROOT").strip()
    makefile = (Path(root) / "include/verilated.mk").read_text()
    m = re.search(r"^CXX = *(\S+)", makefile, re.M)
    path = found(m.group(1) if m else "g++")
    m = re.search(r"^OBJCACHE \?= *(\S+)", makefile, re.M)
    cache = os.environ.get("OBJCACHE", m.group(1) if m else "").split()
    if cache and not shutil.which(cache[0]):
        raise Problem("Verilator compiles with '%s', which is not there; install it or set "
                      "OBJCACHE= in the environment" % cache[0])
    (tmp / "t.cpp").write_text("#include <string_view>\nint main() { return 0; }\n")
    run(path, "-std=c++17", "-o", tmp / "t", tmp / "t.cpp")
    return version(run(path, "--version")), path


def settings():
    """config.py, which an old Python cannot read."""
    if sys.version_info < MIN_PYTHON:
        raise Problem("not checked, Python is too old")
    from . import config
    return config


def check_yosys(tmp):
    path = found(settings().yosys())
    have = version(run(path, "-V"), r"\d+\.\d+(?:\+\d+)?")
    (tmp / "t.sv").write_text("module t(input logic a, b, output logic c);\n"
                              "  assign c = a ^ b;\nendmodule\n")
    try:
        run(path, "-q", "-p", "read_slang %s" % (tmp / "t.sv"))
    except Problem as e:
        raise Problem("%s has no working slang frontend (%s)" % (path, e))
    run(path, "-q", "-p", "read_slang %s; synth -top t; abc -g AND" % (tmp / "t.sv"))
    # It says where the models of the gates are; the gate-level flow asks it.
    where = run(found(str(Path(path).with_name("yosys-config"))), "--datdir").strip()
    if not (Path(where) / "simcells.v").is_file():
        raise Problem("there is no simcells.v in '%s'" % where)
    return have, path


def check_solver(tmp):
    config = settings()
    try:
        command = config.find_solver()
    except RuntimeError:
        raise Problem("cannot find '%s'" % config.solver().split()[0])
    # A solver says 10 or 20 with its exit code, or does not, so it is not looked at.
    cnf = tmp / "t.cnf"
    cnf.write_text("p cnf 2 2\n1 0\n-1 2 0\n")
    out = run(*command, cnf, check=False)
    if not {"1", "2"} <= set(out.split()):
        raise Problem("'%s' prints no model" % " ".join(command))
    return version(run(command[0], "--version", check=False)), command[0]


# What cannot run without a tool.
FLOW, GATE, BOOK = "flow", "gate", "book"

CHECKS = [
    ("Python", check_python, FLOW),
    ("pyslang", check_pyslang, FLOW),
    ("Verilator", check_verilator, FLOW),
    ("C++ compiler", check_cxx, FLOW),
    ("Yosys", check_yosys, GATE),
    ("SAT solver", check_solver, GATE),
    ("openpyxl", check_openpyxl, BOOK),
]


def main(more=(), tested=None):
    """`more` are checks like those in CHECKS, `tested` the versions for them."""
    tested = dict(TESTED, **(tested or {}))
    missing, other = {FLOW: [], GATE: [], BOOK: []}, []
    with tempfile.TemporaryDirectory() as tmp:
        for name, check, needed_by in [*CHECKS, *more]:
            try:
                have, where = check(Path(tmp))
            except Problem as e:
                missing[needed_by].append(name)
                print("%-13s %-3s %s" % (name, "NO", e))
                continue
            note = ""
            if name in tested and have != tested[name]:
                other.append(name)
                note = "  (tested with %s)" % tested[name]
            print("%-13s %-3s %-13s %s%s" % (name, "ok", have, where, note))

    print()
    if missing[FLOW]:
        print("The flow cannot run: %s." % ", ".join(missing[FLOW]))
    elif missing[GATE]:
        print("The flow at RTL level can run. The analysis of faults without effect (waive) and\n"
              "the gate-level flow cannot: %s." % ", ".join(missing[GATE]))
    else:
        print("Everything the flow needs is there.")
    if missing[BOOK]:
        print("Without openpyxl there is no FMEDA workbook, only its CSV file.")
    if other:
        print("Not the version this was tested with: %s. Figures may come out a little\n"
              "different." % ", ".join(other))
    return 1 if missing[FLOW] else 0
