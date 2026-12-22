# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""The names of the tests a program reports on.

A program reports a test by its number. `tests` in [campaign] names a CSV file
that says what the numbers stand for, with the columns `id` and `name`, and
optionally `group`, by which the report adds tests up; doc/config.md has the
rules. It is read when a report is made, never in a campaign.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass

from .config import Config


@dataclass(frozen=True)
class Test:
    name: str
    group: str


def read(cfg: Config) -> dict[int, Test]:
    """What each number stands for; nothing without a file."""
    if cfg.tests is None:
        return {}
    shown = os.path.relpath(cfg.tests)
    try:
        text = cfg.tests.read_text()
    except OSError:
        raise RuntimeError(f"there is no file {shown}, which `tests` in [campaign] "
                           f"names") from None
    lines = [(n, line) for n, line in enumerate(text.splitlines(), 1)
             if line.strip() and not line.lstrip().startswith("#")]
    reader = csv.reader(line for _, line in lines)
    header = [h.strip() for h in next(reader, [])]
    if not {"id", "name"} <= set(header):
        raise RuntimeError(f"{shown}: the first line has to name the columns, `id`, `name` and "
                           f"optionally `group`")
    tests: dict[int, Test] = {}
    for (n, _), fields in zip(lines[1:], reader):
        row = dict(zip(header, (f.strip() for f in fields)))
        where = f"{shown}:{n}"
        try:
            number = int(row["id"], 0)
        except ValueError:
            raise RuntimeError(f"{where}: `{row['id']}` is not the number of a test") from None
        if not row.get("name"):
            raise RuntimeError(f"{where}: test {number} has no name")
        if number in tests:
            raise RuntimeError(f"{where}: test {number} is there twice")
        tests[number] = Test(row["name"], row.get("group") or row["name"])
    return tests
