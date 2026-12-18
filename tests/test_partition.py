# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0

from faultgrade.enumerate import Signal
from faultgrade.partition import partition


def sig(path, module, var, status="ok", width=1):
    return Signal(path=path, module=module, var=var, width=width, kind="var", type="logic",
                  unit="", status=status)


def test_every_instance_of_a_variable_in_one_group():
    # Forcing a variable of a module forces it in all of its instances: they
    # are one fault simulator's.
    signals = [sig("u_a.x", "m", "x"), sig("u_b.x", "m", "x"), sig("u_a.y", "m", "y")]
    groups = partition(signals, 2)
    assert [g.atoms for g in groups] == [[("m", "x")], [("m", "y")]]
    assert [s.path for s in groups[0].signals] == ["u_a.x", "u_b.x"]


def test_an_array_counts_once():
    signals = [sig(f"u.mem[{i}]", "m", "mem") for i in range(8)] + [sig("u.z", "m", "z")]
    groups = partition(signals, 2)
    assert len(groups) == 1 and groups[0].variables == 2


def test_a_variable_bigger_than_a_group_is_one_of_its_own():
    signals = [sig("u_a.x", "m", "x"), sig("u_b.x", "m", "x"), sig("u_c.x", "m", "x"),
               sig("u.y", "n", "y")]
    groups = partition(signals, 2)
    assert [g.variables for g in groups] == [3, 1]


def test_only_signals_that_are_ok():
    signals = [sig("u.a", "m", "a"), sig("u.b", "m", "b", status="excluded"),
               sig("u.c", "m", "c", status="skipped:string")]
    groups = partition(signals, 10)
    assert [s.path for g in groups for s in g.signals] == ["u.a"]


def test_names_and_bits():
    signals = [sig(f"u.s{i}", "m", f"s{i}", width=4) for i in range(5)]
    groups = partition(signals, 2)
    assert [g.name for g in groups] == ["c00", "c01", "c02"]
    assert [g.bits for g in groups] == [8, 8, 4]
