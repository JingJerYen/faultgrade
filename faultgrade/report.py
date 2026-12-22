# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Coverage of one campaign, by unit.

The coverage is over the faults that are not waived: those the analysis
(waive.py) did not show to be without effect. Waived faults are injected like
any other; one that does anything but pass silently contradicts the analysis
and is listed.

What a run counts as detected: a signature mismatch, a trap, a hang, or an end
without a readable result, which counts because the system is assumed to take
anything but a correct pass, in time, for a failure. The report gives how many
of each in one line. Of the faults missed, those that made the design's
outputs differ from the fault-free run are listed: they reached the world
around the design undetected.

A fault without a result (not run, simulation error, could not be injected)
counts as not detected, so that a campaign that went wrong in part can only
understate the coverage. The report says so at the top and fails.

The simulator judges every run a second time, as a monitor outside the design
would that is sent every test's result (sim/driver.cpp). The report says in a
line whether that monitor detects more than the program, and by which rules.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from . import db, testnames, waive
from .campaign import campaign_db
from .config import Config
from .partition import chunk_of, read_manifest

# Why a fault has no result. "not_run" is not in the database: it is a fault
# without a row.
_NO_RESULT = [("not_run", "not run"), (db.SIM_ERROR, "simulation error"),
              (db.NOT_INJECTABLE, "could not be injected")]


def _no_result(c: Counter) -> int:
    return sum(c[o] for o, _ in _NO_RESULT)


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:.2f}" if d else "-"


# The monitor's rules, in the order the report lists them.
_RULES = [
    ("count", "the program reported a pass before every test had reported"),
    ("value", "a test's result was not 0, and the program passed all the same"),
    ("order", "a test out of turn, twice, or one too many"),
    ("early", "a report sooner than the window allows"),
    ("late", "a report, or the pass, later than the window allows"),
]


def _counts(cfg: Config, con) -> tuple[list[str], dict[str, Counter]]:
    """Per unit: faults, waived, kept, detected, missed, observed, no result,
    and how the kept ones were detected. Units in the order of the
    configuration, those it does not name after them."""
    per: dict[str, Counter] = {}
    for unit, outcome, reason, n in con.execute(
            "SELECT unit_of(f.signal), r.outcome, w.reason, COUNT(*) FROM fault f "
            "LEFT JOIN result r ON r.fault_id = f.id LEFT JOIN waive w ON w.fault_id = f.id "
            "GROUP BY 1, 2, 3"):
        c = per.setdefault(unit, Counter())
        c["faults"] += n
        if reason:
            c["waived"] += n
            c[f"waived {reason}"] += n
            continue
        c["kept"] += n
        if outcome in db.DETECTED:
            c["detected"] += n
            c[outcome] += n
        else:
            c["missed"] += n
            c["observed"] += n * (outcome == db.UNDETECTED_OBSERVED)
            c["no result"] += n * (outcome is None or outcome in (db.SIM_ERROR,
                                                                   db.NOT_INJECTABLE))
            c[outcome or "not_run"] += n
    units = [u.name for u in cfg.units if u.name in per]
    units += [u for u in per if u not in units]
    return units, per


def _headline(t: Counter) -> str:
    """The coverage and what it is of; the report puts "Coverage" before it."""
    text = f"{_pct(t['detected'], t['kept'])} %: {t['detected']} of {t['kept']} faults detected"
    return text + (f" ({t['faults']} in all, {t['waived']} waived)" if t["waived"] else "")


# How a detected fault was detected, as the report names it.
_HOW = [(db.DETECTED_SIGNATURE, "signature"), (db.DETECTED_TRAP, "trap"),
        (db.DETECTED_HANG, "hang"), (db.ABNORMAL_END, "abnormal end")]


def _monitor(con, window: tuple[int, int], detected: int) -> list[str]:
    """The second judgement of every run, by the monitor outside the design, in
    a line; more if it does not agree with the program."""
    only: Counter = Counter()   # rule -> faults the monitor detects and the program does not
    lost = 0
    for outcome, verdict, n in con.execute(
            "SELECT r.outcome, r.monitor, COUNT(*) FROM fault f "
            "JOIN result r ON r.fault_id = f.id LEFT JOIN waive w ON w.fault_id = f.id "
            "WHERE w.reason IS NULL GROUP BY 1, 2"):
        program = outcome in db.DETECTED
        monitor = verdict is not None and verdict != "pass"
        lost += n * (program and not monitor)
        if monitor and not program:
            only[verdict] += n
    if not only:
        lines = [f"detects the same {detected} faults"]
    else:
        more = sum(only.values())
        why = ", ".join(f"{n} {r}" for r, n in
                        sorted(only.items(), key=lambda x: [r for r, _ in _RULES].index(x[0])
                               if x[0] in [r for r, _ in _RULES] else 99))
        lines = [f"detects {more} more: {why}"]
        lines += [f"  {r}: {text}" for r, text in _RULES if only[r]]
        lines.append(f"  window: {window[0]} to {window[1]} cycles from one report to the next")
    if lost:
        lines.append(f"ERROR: {lost} faults are detected by the program and not by the monitor")
    return lines


def summary(cfg: Config, name: str) -> list[str]:
    """Coverage in a few lines, for the end of `faultgrade rtl`."""
    con = db.with_units(db.connect(campaign_db(cfg, name)), cfg.unit_of)
    db.load_waive(con, waive.read(cfg.faults_dir / "waive.csv"))
    units, per = _counts(cfg, con)
    con.close()
    total = sum(per.values(), Counter())
    lines = [_headline(total)]
    row = ""
    for u in units:
        cell = f"{u} {_pct(per[u]['detected'], per[u]['kept'])} %"
        if row and len(row) + len(cell) > 76:
            lines.append(row)
            row = ""
        row += (" " * 3 if row else "") + cell
    lines.append(row)
    if total["no result"]:
        lines.append(f"WARNING: {total['no result']} faults have no result and count as not "
                     f"detected")
    return lines


_OBSERVED_SHOWN = 10


def _wrapped(label: str, items: list[str], width: int = 80) -> str:
    """`label` and the items after it, on as many lines as they need."""
    lines, row = [], ""
    for item in items:
        if row and 14 + len(row) + 3 + len(item) > width:
            lines.append(row)
            row = ""
        row += ("   " if row else "") + item
    lines.append(row)
    return "\n".join(f"{label if i == 0 else '':<14}{r}" for i, r in enumerate(lines))


def report(cfg: Config, name: str, csv_out: Path | None,
           run_command: str = "faultgrade rtl") -> int:
    con = db.with_units(db.connect(campaign_db(cfg, name, run_command)), cfg.unit_of)
    prog = con.execute("SELECT golden_cycles, monitor_min, monitor_max FROM program").fetchone()
    tests = testnames.read(cfg)
    # The analysis may have been run, or run again, after the campaign.
    db.load_waive(con, waive.read(cfg.faults_dir / "waive.csv"))
    units, per = _counts(cfg, con)
    total = sum(per.values(), Counter())
    any_waived = total["waived"] > 0
    incomplete = total["no result"]

    print(f"Campaign {name}: {prog[0]} cycles fault-free")
    from .faultlist import info
    if listed := info(cfg):
        print(f"Fault list: {listed['file']}, {total['faults']} of {listed['all']} faults")
    print()
    if incomplete:
        why = Counter()
        for c in per.values():
            for o, text in _NO_RESULT:
                why[text] += c[o]
        print(f"WARNING: {incomplete} faults have no result ("
              + ", ".join(f"{n} {t}" for t, n in why.items() if n) + "). They count as not")
        print("detected: the coverage below is a lower bound.")
        print()
    print("Coverage " + _headline(total))
    print()

    cols = [("faults", "faults")]
    if any_waived:
        cols += [("waived", "waived"), ("kept", "kept")]
    cols += [("detected", "detected"), ("%", None), ("missed", "missed"),
             ("observed", "observed")]
    if incomplete:
        cols.append(("no result", "no result"))
    width = max([len(u) for u in units] + [len("total"), 10]) + 2

    def line(unit: str, c: Counter) -> str:
        cells = [_pct(c["detected"], c["kept"]) if key is None else str(c[key])
                 for _, key in cols]
        return f"{unit:<{width}}" + "".join(f"{v:>{max(len(h), 6) + 2}}"
                                             for (h, _), v in zip(cols, cells))

    head = f"{'unit':<{width}}" + "".join(f"{h:>{max(len(h), 6) + 2}}" for h, _ in cols)
    print(head)
    print("-" * len(head))
    for u in units:
        print(line(u, per[u]))
    print("-" * len(head))
    print(line("total", total))
    print()

    how = [f"{text} {total[o]}" for o, text in _HOW if total[o]]
    print(f"{'Detected by:':<14}{', '.join(how) or 'nothing'}")
    if prog[1] is not None:
        mon = _monitor(con, prog[1:], total["detected"])
        print(f"{'Monitor:':<14}{mon[0]}")
        for extra in mon[1:]:
            print(" " * 14 + extra)

    # Which test was running when a fault showed. A fault is counted under
    # the first test that catches it, since the program stops there. A fault
    # can also garble the number the program reports, or strike outside any
    # test: those are under "other". Tests of one group are added up.
    known = [t for (t,) in con.execute("SELECT id FROM test ORDER BY id")]
    if known:
        shown = {t: tests[t].group if t in tests else t for t in known}
        by_test: Counter = Counter({s: 0 for s in shown.values()})
        for test, n in con.execute(
                "SELECT r.test, COUNT(*) FROM result r LEFT JOIN waive w "
                "ON w.fault_id = r.fault_id WHERE w.reason IS NULL AND r.outcome IN "
                "(?, ?, ?, ?) GROUP BY 1", tuple(db.DETECTED)):
            by_test[shown.get(test, "other")] += n
        print(_wrapped("Tests:", [f"{t}: {n}" for t, n in by_test.items()]))

    fixed = con.execute(
        "SELECT end_result, COUNT(*) FROM result WHERE detail LIKE 'status=%' "
        "AND end_result IN ('PASS', 'FAIL', 'TRAP') GROUP BY 1 ORDER BY 1").fetchall()
    if fixed:
        print(f"{'Status words:':<14}{sum(n for _, n in fixed)} read with one wrong bit: "
              + ", ".join(f"{n} {r}" for r, n in fixed))

    wrong = []
    if any_waived:
        reasons = sorted((k.split()[1], n) for k, n in total.items() if k.startswith("waived "))
        wrong = con.execute(
            "SELECT f.signal, f.bit, f.sa, w.reason, r.outcome FROM waive w "
            "JOIN fault f ON f.id = w.fault_id JOIN result r ON r.fault_id = f.id "
            "WHERE r.outcome NOT IN (?, ?) ORDER BY f.id",
            (db.UNDETECTED_SILENT, db.NOT_INJECTABLE)).fetchall()
        checked = con.execute("SELECT COUNT(*) FROM waive w JOIN result r "
                              "ON r.fault_id = w.fault_id").fetchone()[0]
        text = ", ".join(f"{n} {r}" for r, n in reasons)
        if wrong:
            print(f"{'Waived:':<14}{text}")
            print(f"ERROR: {len(wrong)} waived faults had an effect in simulation. "
                  f"The analysis is wrong about them:")
            for signal, bit, sa, reason, outcome in wrong[:20]:
                print(f"  {signal}[{bit}] SA{sa}: waived as {reason}, was {outcome}")
            if len(wrong) > 20:
                print(f"  ... and {len(wrong) - 20} more")
        else:
            print(f"{'Waived:':<14}{text}; all {checked} passed silently, as the analysis says")
    else:
        print(f"{'Waived:':<14}none; `faultgrade rtl waive` finds the faults without effect")

    observed = con.execute(
        "SELECT f.signal, f.bit, f.sa, unit_of(f.signal), r.obs_first_diff FROM fault f "
        "JOIN result r ON r.fault_id = f.id LEFT JOIN waive w ON w.fault_id = f.id "
        "WHERE w.reason IS NULL AND r.outcome = ? ORDER BY f.id",
        (db.UNDETECTED_OBSERVED,)).fetchall()
    if observed:
        print()
        print("Missed and observed: these reached the outputs of the design undetected")
        # A signal of one bit is named without its index.
        wide = {s for (s,) in con.execute(
            "SELECT signal FROM fault GROUP BY signal HAVING MAX(bit) > 0")}
        names = [f"{s}{f'[{b}]' if s in wide else ''} SA{sa}"
                 for s, b, sa, _, _ in observed[:_OBSERVED_SHOWN]]
        w = max(len(n) for n in names)
        for n, (_, _, _, unit, cycle) in zip(names, observed):
            print(f"  {n:<{w}}  {unit:<{width}}from cycle {cycle}")
        if len(observed) > _OBSERVED_SHOWN:
            print(f"  ... and {len(observed) - _OBSERVED_SHOWN} more: "
                  f"`{'faultgrade gate report' if run_command == 'faultgrade gate' else 'faultgrade rtl report'} "
                  f"--csv faults.csv` lists every fault")
    print()
    print("missed: not detected. observed: of those, the ones that made the design's outputs")
    print("differ from the fault-free run.")

    if csv_out:
        # The group a signal is in now, to run a fault again by hand.
        try:
            where = chunk_of(read_manifest(cfg))
        except FileNotFoundError:
            where = {}
        with open(csv_out, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["signal", "bit", "sa", "unit", "module", "group", "waived", "outcome",
                        "end_result", "end_cycle", "value", "test", "obs_differs",
                        "obs_first_diff", "detail", "monitor"])
            for row in con.execute(
                    "SELECT f.signal, f.bit, f.sa, unit_of(f.signal), f.module, w.reason, r.outcome, "
                    "r.end_result, r.end_cycle, r.value, r.test, r.obs_differs, "
                    "r.obs_first_diff, r.detail, r.monitor "
                    "FROM fault f LEFT JOIN result r ON r.fault_id = f.id "
                    "LEFT JOIN waive w ON w.fault_id = f.id ORDER BY f.id"):
                test = tests[row[10]].name if row[10] in tests else row[10]
                w.writerow([*row[:5], where.get(row[0], ""), *row[5:10], test, *row[11:]])
    return 1 if incomplete or wrong else 0
