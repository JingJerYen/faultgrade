# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0

import pytest

from conftest import write
from faultgrade import sources


def test_file_list(tmp_path, monkeypatch):
    monkeypatch.setenv("FG_TEST_LIB", str(tmp_path / "lib"))
    write(tmp_path / "more.f", "c.sv\n")
    f = write(tmp_path / "rtl/files.f", """\
// a comment
a.sv b.sv   # another
+incdir+inc+../inc2
+define+X=1+Y
-y ${FG_TEST_LIB} +libext+.sv+.v
-v ../cells.v
-f ../more.f
""")
    src = sources.read(f)
    rtl = tmp_path / "rtl"
    assert src.files == [rtl / "a.sv", rtl / "b.sv", tmp_path / "c.sv"]
    assert src.incdirs == [rtl / "inc", tmp_path / "inc2"]
    assert src.defines == ["X=1", "Y"]
    assert src.libdirs == [tmp_path / "lib"]
    assert src.libexts == [".sv", ".v"]
    assert src.libfiles == [tmp_path / "cells.v"]


def test_unknown_option(tmp_path):
    f = write(tmp_path / "files.f", "+warn+all\n")
    with pytest.raises(RuntimeError, match="not known here"):
        sources.read(f)


def test_missing_list(tmp_path):
    with pytest.raises(RuntimeError, match="no file list"):
        sources.read(tmp_path / "nope.f")


def test_write_is_left_alone_when_the_same(tmp_path):
    src = sources.Sources(files=[tmp_path / "a.sv"], defines=["X"])
    out = src.write(tmp_path / "out.f")
    before = out.stat().st_mtime_ns
    src.write(out)
    assert out.stat().st_mtime_ns == before
    assert out.read_text().splitlines() == ["+define+X", str(tmp_path / "a.sv")]
