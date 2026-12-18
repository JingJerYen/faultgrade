# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""The campaign database: one SQLite file per program.

    program  the program and what a fault-free run of it looks like (one row)
    test     the tests the program reports on in a fault-free run
    fault    every fault of the campaign: a signal, a bit, a stuck value
    result   what happened when the fault was injected; no row = not run yet
    waive    the faults the analysis found to have no effect, and why

Faults carry their declaring module, which comes from the sources like the
fault itself. They do not carry what the configuration decides and can change
without a result changing: the group a fault is simulated in, and the unit it
is counted under. Those are looked up when they are needed.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS program (
    name            TEXT PRIMARY KEY,
    sha256          TEXT NOT NULL,
    golden_cycles   INTEGER NOT NULL,
    golden_signature TEXT,
    golden_obs_hash TEXT NOT NULL,
    max_cycles      INTEGER NOT NULL,
    monitor_min     INTEGER,    -- the window of the monitor that judged the runs
    monitor_max     INTEGER,    -- as well; NULL if the program reports no tests
    inputs          TEXT        -- digest of what the simulators were built from
);
CREATE TABLE IF NOT EXISTS test (
    id      INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS fault (
    id      INTEGER PRIMARY KEY,
    signal  TEXT NOT NULL,
    bit     INTEGER NOT NULL,
    sa      INTEGER NOT NULL,
    module  TEXT NOT NULL,
    var     TEXT NOT NULL,
    UNIQUE (signal, bit, sa)
);
CREATE TABLE IF NOT EXISTS result (
    fault_id        INTEGER PRIMARY KEY REFERENCES fault(id),
    outcome         TEXT NOT NULL,
    end_result      TEXT,
    end_cycle       INTEGER,
    value           TEXT,       -- the last value that was reported
    test            INTEGER,    -- the test that was running when the run ended
    obs_differs     INTEGER,    -- did the design's outputs ever differ from the golden run
    obs_first_diff  INTEGER,    -- first cycle they did
    inject_cycle    INTEGER,
    detail          TEXT,
    monitor         TEXT        -- the monitor's verdict: pass, or the rule that was broken
);
CREATE TABLE IF NOT EXISTS waive (
    fault_id    INTEGER PRIMARY KEY REFERENCES fault(id),
    reason      TEXT NOT NULL       -- CONST0 | CONST1 | UNOBSERVABLE
);
"""

# Outcomes of one injected fault.
DETECTED_SIGNATURE = "detected_signature"    # the program's own check failed
DETECTED_TRAP = "detected_trap"              # the program took a trap it did not expect
DETECTED_HANG = "detected_hang"              # the program did not finish in time
ABNORMAL_END = "abnormal_end"                # ended without a readable result; detected
UNDETECTED_OBSERVED = "undetected_observed"  # passed, yet the design's outputs differed
UNDETECTED_SILENT = "undetected_silent"      # passed, and nothing left the design
NOT_INJECTABLE = "not_injectable"            # the simulator could not force the bit
SIM_ERROR = "sim_error"                      # the simulation itself went wrong

DETECTED = [DETECTED_SIGNATURE, DETECTED_TRAP, DETECTED_HANG, ABNORMAL_END]

OUTCOMES = [DETECTED_SIGNATURE, DETECTED_TRAP, DETECTED_HANG, ABNORMAL_END,
            UNDETECTED_OBSERVED, UNDETECTED_SILENT, NOT_INJECTABLE, SIM_ERROR]


def load_waive(con: sqlite3.Connection, rows: list[tuple[str, int, int, str]]) -> int:
    """Replace the waive table with `rows` (signal, bit, sa, reason)."""
    con.execute("DELETE FROM waive")
    con.executemany("INSERT OR IGNORE INTO waive SELECT id, ? FROM fault "
                    "WHERE signal = ? AND bit = ? AND sa = ?",
                    [(reason, signal, bit, sa) for signal, bit, sa, reason in rows])
    con.commit()
    return con.execute("SELECT COUNT(*) FROM waive").fetchone()[0]


# Raised whenever the tables change, so that a database made by an older
# version of the flow is refused instead of misread.
SCHEMA_VERSION = 5


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    existing = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'fault'").fetchone()
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if existing and version != SCHEMA_VERSION:
        con.close()
        raise RuntimeError(f"{path} was made by another version of the flow. "
                           f"Run the campaign again with --fresh.")
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return con


def with_units(con: sqlite3.Connection, unit_of) -> sqlite3.Connection:
    """`con` with unit_of(signal) in SQL: the unit a fault is counted under, as
    the configuration has it now."""
    con.create_function("unit_of", 1, unit_of, deterministic=True)
    return con
