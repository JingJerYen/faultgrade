# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Names for the numbers of the tests: reading them, and what the report does
with them."""

import csv

import pytest

from conftest import MINIMAL, write
from faultgrade import config, db, report, testnames

NAMES = "id,name,group\n513,alu_1,alu\n0x200,alu_0,alu\n768,mul_0,\n"


def read(minimal, text):
    write(minimal, MINIMAL + '[campaign]\ntests = "tests.csv"\n')
    write(minimal.parent / "tests.csv", text)
    return testnames.read(config.load(minimal))


def test_no_file_named(minimal):
    assert testnames.read(config.load(minimal)) == {}


def test_names_and_groups(minimal):
    assert read(minimal, "# made by hand\n" + NAMES) == {
        512: testnames.Test("alu_0", "alu"), 513: testnames.Test("alu_1", "alu"), 768: testnames.Test("mul_0", "mul_0")}


def test_without_the_column_group(minimal):
    assert read(minimal, "name,id\nalu,2\n") == {2: testnames.Test("alu", "alu")}


@pytest.mark.parametrize("text,error", [
    ("", "has to name the columns"),
    ("id,group\n1,a\n", "has to name the columns"),
    ("id,name\nx,alu\n", "tests.csv:2: `x` is not the number of a test"),
    ("id,name\n1,\n", "tests.csv:2: test 1 has no name"),
    ("id,name\n1\n", "tests.csv:2: test 1 has no name"),
    ("# a\nid,name\n1,a\n\n1,b\n", "tests.csv:5: test 1 is there twice"),
])
def test_bad_file(minimal, text, error):
    with pytest.raises(RuntimeError, match=error):
        read(minimal, text)


def test_missing_file(minimal):
    write(minimal, MINIMAL + '[campaign]\ntests = "nope.csv"\n')
    with pytest.raises(RuntimeError, match="there is no file .*nope.csv"):
        testnames.read(config.load(minimal))


@pytest.fixture
def campaign(minimal):
    """A campaign of five faults, each detected in another test; 999 is a
    number the program never reports without a fault, and 1024 has no name."""
    con = db.connect(minimal.parent / "build/campaign/p/results.db")
    con.execute("INSERT INTO program VALUES ('p', '', 100, '0', '0', 200, 1, 50, '')")
    con.executemany("INSERT INTO test VALUES (?)", [(512,), (513,), (768,), (1024,)])
    for i, test in enumerate([512, 513, 768, 1024, 999], 1):
        con.execute("INSERT INTO fault VALUES (?, 'u_dut.a', ?, 0, 'm', 'a')", (i, i))
        con.execute("INSERT INTO result (fault_id, outcome, test, monitor) VALUES (?, ?, ?, 'value')",
                    (i, db.DETECTED_SIGNATURE, test))
    con.commit()
    con.close()
    write(minimal.parent / "build/faults/manifest.json", '{"chunks": []}')
    return minimal


def printed(cfg_file, capsys):
    out = cfg_file.parent / "faults.csv"
    assert report.report(config.load(cfg_file), "p", out) == 0
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("Tests:"))
    return line.split(None, 1)[1], [r["test"] for r in csv.DictReader(open(out))]


def test_report_with_numbers(campaign, capsys):
    assert printed(campaign, capsys) == (
        "512: 1   513: 1   768: 1   1024: 1   other: 1", ["512", "513", "768", "1024", "999"])


def test_report_with_names(campaign, capsys):
    read(campaign, NAMES)
    assert printed(campaign, capsys) == (
        "alu: 2   mul_0: 1   1024: 1   other: 1", ["alu_0", "alu_1", "mul_0", "1024", "999"])
