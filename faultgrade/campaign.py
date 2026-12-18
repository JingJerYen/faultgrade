# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Run a fault campaign: one program against every fault in the list.

Three steps, each resting on the one before:

  1. golden run   the program on the simulator with nothing forceable. It has
                  to pass; its length, value and per-cycle outputs are the
                  reference for everything else.
  2. good runs    the program on each chunk's simulator with no fault. It must
                  match the golden run exactly, or that simulator is not used:
                  marking signals forceable must not change the design.
  3. fault runs   one simulation per fault.

Results go to a database as they come in, so a campaign that is interrupted
picks up where it stopped when the same command is run again.

Every run is judged twice: by the program, which is the outcome, and by the
simulator's model of a monitor outside the design (sim/driver.cpp), which is told
what the fault-free run reported and when.
"""

from __future__ import annotations

import csv
import hashlib
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from . import db, stamps, ui, waive
from .build import GOLDEN, sim_binary
from .config import Config, cpus
from .partition import chunk_of, read_manifest

_FIELD = re.compile(r'(\w+)=("[^"]*"|\S+)')

# The name of the campaign of a testbench that reads no program.
NO_PROGRAM = "selftest"


def program_args(program: Path | None) -> list[str]:
    """How the testbench is given the program: as +program=, if there is one."""
    return [f"+program={program.resolve()}"] if program else []


_READS_PROGRAM = re.compile(r'\$(value|test)\$plusargs\s*\(\s*"program=')


def reads_program(cfg: Config) -> Path | None:
    """The file of the testbench that reads +program=, if one does."""
    for f in cfg.testbench:
        try:
            if _READS_PROGRAM.search(f.read_text(errors="replace")):
                return f
        except OSError:
            pass
    return None


def need_program(cfg: Config, program: Path | None, usage: str) -> None:
    """Stop with the command to give, if the testbench reads a program and has
    none. `usage` is that command, with [program] for the program."""
    if program is None and (where := reads_program(cfg)):
        ui.failed()
        raise RuntimeError(f"no program given, and {ui.shown(where)} needs one:\n\n    {usage}")


def _said(out: str, err: str | None) -> str:
    lines = out.rstrip().splitlines()[-20:]
    return (f"The simulator ended with {err or 'no pass'}:\n" +
            "\n".join(f"    {line}" for line in lines))


def parse_line(out: str, event: str) -> dict[str, str] | None:
    """The key=value fields of the last `FG <event>` line, or None."""
    found = None
    for line in out.splitlines():
        if line.startswith(f"FG {event} ") or line == f"FG {event}":
            found = {k: v.strip('"') for k, v in _FIELD.findall(line)}
    return found


def campaign_dir(cfg: Config, name: str) -> Path:
    return cfg.build / "campaign" / name


def campaign_db(cfg: Config, name: str, run_command: str | None = None) -> Path:
    """The results of the campaign `name`. If there are none, the error names
    the campaigns there are: a common slip is a path where the name belongs."""
    path = campaign_dir(cfg, name) / "results.db"
    if path.exists():
        return path
    run_command = run_command or ("faultgrade gate" if cfg.build.name == "gate"
                                  else "faultgrade rtl")
    there = sorted(p.parent.name for p in (cfg.build / "campaign").glob("*/results.db"))
    found = (f"there is: {', '.join(there)}" if there
             else f"there is none yet; `{run_command} [program]` makes one")
    raise RuntimeError(f"no campaign '{name}' in {ui.shown(cfg.build / 'campaign')}; {found}")


@dataclass
class Golden:
    cycles: int
    value: str | None
    obs_hash: str
    obs_file: Path
    max_cycles: int
    tests: list[int]    # the tests it reported on, in order
    monitor: list[str]  # the simulator's options for the monitor; none without tests
    monitor_min: int | None = None
    monitor_max: int | None = None


def _run(cmd: list[str], timeout: float) -> tuple[str, str | None]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return p.stdout, None if p.returncode in (0, 2) else f"exit code {p.returncode}"
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return out, f"no result after {timeout:.0f} s"
    except OSError as e:
        # The simulator is not there or cannot be started.
        return "", f"cannot run {cmd[0]}: {e.strerror}"


def golden_run(cfg: Config, program: Path | None, out_dir: Path,
               usage: str = "faultgrade rtl [program]") -> Golden:
    """`usage` is the command with a program, for the error if the testbench
    needs one and was given none."""
    obs = out_dir / "golden.obs"
    out, err = _run([str(sim_binary(cfg, GOLDEN)), *program_args(program), "--quiet",
                     "--obs-out", str(obs)], cfg.wall_timeout)
    end = parse_line(out, "END")
    if err or not end or end.get("result") != "PASS":
        if end and not err:
            err = f"result {end.get('result')}"
        if program:
            raise RuntimeError(f"{program.name} does not pass on the simulator without "
                               f"faults.\n{_said(out, err)}")
        raise RuntimeError(f"the testbench does not pass without a program. If it needs one:"
                           f"\n\n    {usage}\n\n{_said(out, err)}")
    cycles = int(end["cycle"])
    reports = [(int(c), int(t)) for c, t in
               re.findall(r"^FG TEST cycle=(\d+) test=(\d+)", out, re.M)]
    tests = [t for _, t in reports]
    golden = Golden(cycles=cycles, value=end.get("value"), obs_hash=end["obs_hash"],
                    obs_file=obs, max_cycles=int(cycles * cfg.hang_factor) + 1000, tests=tests,
                    monitor=[])
    if reports:
        # The monitor's window, from how far apart the reports of this run are:
        # the first counts from reset.
        at = [0] + [c for c, _ in reports]
        gaps = [b - a for a, b in zip(at, at[1:])]
        golden.monitor_min = int(min(gaps) * cfg.monitor_window[0])
        golden.monitor_max = int(max(gaps) * cfg.monitor_window[1])
        golden.monitor = ["--monitor-tests", ",".join(map(str, tests)), "--monitor-min",
                          str(golden.monitor_min), "--monitor-max", str(golden.monitor_max)]
    return golden


def good_run(cfg: Config, chunk: str, program: Path | None,
             golden: Golden) -> tuple[bool, str]:
    out, err = _run([str(sim_binary(cfg, chunk)), *program_args(program), "--quiet", "--obs-ref",
                     str(golden.obs_file), "--max-cycles", str(golden.max_cycles),
                     *golden.monitor], cfg.wall_timeout)
    end = parse_line(out, "END")
    if err or not end:
        return False, err or "no result"
    same = (end.get("result") == "PASS" and int(end["cycle"]) == golden.cycles
            and end.get("value") == golden.value and end.get("obs") == "same"
            and end.get("monitor", "pass") == "pass")
    return same, "" if same else f"differs from the run without a fault: {end}"


def classify(out: str, err: str | None) -> dict:
    """Turn one fault run's output into a result row."""
    abort = parse_line(out, "ABORT")
    if abort:
        return {"outcome": db.NOT_INJECTABLE, "detail": abort.get("reason")}
    inject = parse_line(out, "INJECT")
    end = parse_line(out, "END")
    if err or not end or not inject:
        return {"outcome": db.SIM_ERROR,
                "detail": err or ("fault was never injected" if end else "no result")}
    result = end.get("result")
    differs = end.get("obs") == "differs"
    row = {
        "end_result": result,
        "end_cycle": int(end["cycle"]),
        "value": end.get("value"),
        "test": int(end["test"]) if "test" in end else None,
        "obs_differs": int(differs),
        "obs_first_diff": int(end["obs_first_diff"]) if "obs_first_diff" in end else None,
        "inject_cycle": int(inject["cycle"]),
        # The status word as written, when the simulator read it as something else.
        "detail": f"status={end['status']}" if "status" in end else None,
        "monitor": end.get("monitor"),
    }
    row["outcome"] = {
        "FAIL": db.DETECTED_SIGNATURE,
        "TRAP": db.DETECTED_TRAP,
        "TIMEOUT": db.DETECTED_HANG,
        "PASS": db.UNDETECTED_OBSERVED if differs else db.UNDETECTED_SILENT,
    }.get(result, db.ABNORMAL_END)
    return row


def force_signal(signal: str, bit: int, sa: int, chunk: str) -> tuple[str, int, int]:
    """What the simulator has to force for a fault: here, the faulty bit itself."""
    return signal, bit, sa


def _fault_run(cfg: Config, program: Path | None, golden: Golden, fault: tuple,
               force) -> tuple[int, dict]:
    fault_id, signal, bit, sa, chunk = fault
    signal, bit, value = force(signal, bit, sa, chunk)
    out, err = _run([str(sim_binary(cfg, chunk)), *program_args(program), "--quiet", "--obs-ref",
                     str(golden.obs_file), "--max-cycles", str(golden.max_cycles),
                     "--inject-signal", signal, "--inject-bit", str(bit), "--inject-type",
                     str(value), *golden.monitor], cfg.wall_timeout)
    return fault_id, classify(out, err)


def _load_faults(con, manifest: list[dict], keep: set | None = None) -> bool:
    """Put the fault list in the database, only the faults in `keep` if it is
    given; False if the database holds a different one."""
    rows = []
    for c in manifest:
        with open(c["signals"], newline="") as f:
            for s in csv.DictReader(f):
                for bit in range(int(s["width"])):
                    for sa in (0, 1):
                        if keep is None or (s["path"], bit, sa) in keep:
                            rows.append((s["path"], bit, sa, s["module"], s["var"]))
    con.executemany("INSERT OR IGNORE INTO fault (signal, bit, sa, module, var) "
                    "VALUES (?, ?, ?, ?, ?)", rows)
    con.commit()
    return con.execute("SELECT COUNT(*) FROM fault").fetchone()[0] == len(rows)


_RESULT_COLS = ["outcome", "end_result", "end_cycle", "value", "test", "obs_differs",
                "obs_first_diff", "inject_cycle", "detail", "monitor"]


def run(cfg: Config, program: Path | None, name: str, jobs: int, only_chunks: list[str] | None,
        limit: int | None, fresh: bool = False, force=force_signal,
        command: str = "faultgrade rtl", number: str = "", discard_stale: bool = False) -> int:
    """`force` turns a fault into the bit the simulator forces, and the value.
    The gate-level flow passes its own: there a fault is a pin of a cell, and
    what is forced is a bit of the netlist's stuck-at vectors.

    `command` is how the flow is called, for the next step that the end of the
    output names. `number` is put before the numbers of the steps ("4." makes
    them 4.1, 4.2, 4.3) when the campaign is a step of `faultgrade rtl`, which
    also passes `discard_stale`: results got from another program, from
    simulators built from other sources or with another fault list are then
    discarded rather than refused."""
    given = program
    out_dir = campaign_dir(cfg, name)
    out_dir.mkdir(parents=True, exist_ok=True)
    if fresh:
        _discard(out_dir)
    manifest = read_manifest(cfg)
    jobs = jobs or cpus()
    indent = 3 if number else 0
    sub = indent + (4 if number else 3)   # under the text of a step's label

    def label(i: int, text: str) -> str:
        return f"{number}{i} {text}" if number else f"{i}. {text}"

    if not number:
        print(f"Campaign {name}: {ui.shown(given) if given else 'no program'}, results in "
              f"{ui.shown(out_dir)}")

    ui.begin(label(1, "Golden run"), indent)
    try:
        if number:
            usage = command
        else:
            usage = f"{command} campaign"
        need_program(cfg, program, f"{usage} [program]")
        golden = golden_run(cfg, program, out_dir, f"{usage} [program]")
    except RuntimeError:
        ui.failed()
        raise
    ui.end(f"PASS in {golden.cycles} cycles; hang limit {golden.max_cycles} cycles")
    if golden.monitor:
        ui.note(f"monitor: {len(golden.tests)} test{'s' * (len(golden.tests) != 1)}, "
                f"{golden.monitor_min} to "
                f"{golden.monitor_max} cycles apart", sub)

    # Without a program there is nothing to tell builds apart by.
    sha = hashlib.sha256(program.read_bytes()).hexdigest() if program else ""
    inputs = stamps.simulators(cfg.sim_dir / GOLDEN)
    con = db.connect(out_dir / "results.db")
    prev = con.execute("SELECT sha256, inputs FROM program WHERE name = ?", (name,)).fetchone()
    stale = None
    if prev and prev[0] != sha:
        stale = (f"another build of the program {program.name}" if program
                 else "a program, and this time there is none")
    elif prev and prev[1] and prev[1] != inputs:
        stale = "simulators built from other sources"
    if stale and discard_stale:
        con.close()
        _discard(out_dir)
        ui.note(f"the earlier results were got with {stale}; they are discarded", sub)
        con = db.connect(out_dir / "results.db")
    elif stale:
        con.close()
        raise RuntimeError(f"{ui.shown(out_dir / 'results.db')} holds results got with {stale}. "
                           f"Pass --fresh to discard them, or another --name.")
    con.execute("INSERT OR REPLACE INTO program VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (name, sha, golden.cycles, golden.value, golden.obs_hash, golden.max_cycles,
                 golden.monitor_min, golden.monitor_max, inputs))
    con.execute("DELETE FROM test")
    con.executemany("INSERT OR IGNORE INTO test VALUES (?)", [(t,) for t in golden.tests])
    from .faultlist import chosen
    if not _load_faults(con, manifest, chosen(cfg)):
        if not discard_stale:
            con.close()
            raise RuntimeError(f"{ui.shown(out_dir / 'results.db')} was made with another fault "
                               f"list. Pass --fresh to discard it, or another --name.")
        con.close()
        _discard(out_dir)
        ui.note("the earlier results belong to another fault list; they are discarded", sub)
        con = db.connect(out_dir / "results.db")
        con.execute("INSERT INTO program VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (name, sha, golden.cycles, golden.value, golden.obs_hash,
                     golden.max_cycles, golden.monitor_min, golden.monitor_max, inputs))
        con.executemany("INSERT OR IGNORE INTO test VALUES (?)", [(t,) for t in golden.tests])
        _load_faults(con, manifest, chosen(cfg))
    waived = db.load_waive(con, waive.read(cfg.faults_dir / "waive.csv"))

    chunks = [c["name"] for c in manifest if not only_chunks or c["name"] in only_chunks]
    ui.begin(label(2, "Fault-free check"), indent)
    with ThreadPoolExecutor(jobs) as pool:
        checks = list(pool.map(lambda c: (c, *good_run(cfg, c, program, golden)), chunks))
    usable = {chunk for chunk, ok, _ in checks if ok}
    ui.end(f"{len(usable)} of {len(chunks)} fault simulator{'s' * (len(chunks) != 1)} "
           f"identical to the golden run")
    for chunk, ok, detail in checks:
        if not ok:
            ui.note(f"{chunk} NOT USED: {detail}", sub)

    # Which simulator runs a fault is decided now, from the list as it is cut
    # at present, not from the time the fault came into the database.
    where = chunk_of(manifest)
    todo: list[tuple] = []
    taken: dict[str, int] = {}
    for fault_id, signal, bit, sa in con.execute(
            "SELECT f.id, f.signal, f.bit, f.sa FROM fault f "
            "LEFT JOIN result r ON r.fault_id = f.id "
            "WHERE r.fault_id IS NULL ORDER BY f.id"):
        chunk = where[signal]
        if chunk in usable and (not limit or taken.get(chunk, 0) < limit):
            taken[chunk] = taken.get(chunk, 0) + 1
            todo.append((fault_id, signal, bit, sa, chunk))
    total = con.execute("SELECT COUNT(*) FROM fault").fetchone()[0]
    have = con.execute("SELECT COUNT(*) FROM result").fetchone()[0]
    if todo:
        ui.step(label(3, "Fault runs"), f"{len(todo)} of {total} faults to run, "
                f"{jobs} jobs" + (f"; {have} have a result already" if have else ""), indent)
    elif have == total:
        ui.step(label(3, "Fault runs"), f"all {total} faults have a result; --fresh runs "
                f"them again", indent)
    else:
        ui.step(label(3, "Fault runs"), f"{have} of {total} faults have a result; the "
                f"others are not in the simulators used here", indent)
    if waived:
        ui.note(f"{waived} of them are waived; they are simulated all the same", sub)

    start = last = time.monotonic()
    done = 0
    sql = (f"INSERT OR REPLACE INTO result (fault_id, {', '.join(_RESULT_COLS)}) "
           f"VALUES (?, {', '.join('?' * len(_RESULT_COLS))})")
    with ThreadPoolExecutor(jobs) as pool:
        futures = [pool.submit(_fault_run, cfg, program, golden, f, force) for f in todo]
        try:
            for fut in as_completed(futures):
                fault_id, row = fut.result()
                con.execute(sql, (fault_id, *(row.get(c) for c in _RESULT_COLS)))
                done += 1
                now = time.monotonic()
                if now - last >= 10 or done == len(todo):
                    con.commit()
                    rate = done / (now - start)
                    left = (len(todo) - done) / rate if rate else 0
                    ui.note(f"{done}/{len(todo)}  {rate:.0f} runs/s" + (
                        f"  about {ui.duration(left)} left" if done < len(todo) else ""),
                        sub + 2)
                    last = now
        except KeyboardInterrupt:
            for fut in futures:
                fut.cancel()
            con.commit()
            print("interrupted; the same command continues where it stopped", file=sys.stderr)
            return 130
    con.commit()
    con.close()
    if todo:
        ui.note(f"done in {ui.duration(time.monotonic() - start)}", sub)
    if len(usable) != len(chunks):
        print(f"error: {len(chunks) - len(usable)} of {len(chunks)} fault simulators could not "
              f"be used, so their faults have no result. Build them again and run the campaign "
              f"once more.", file=sys.stderr)
        return 1
    if not number:
        print(f"Next: {command} report {which(given, name)}".rstrip())
    return 0


def which(program: Path | None, name: str) -> str:
    """What names the campaign on the command line: the program, if its
    file name is the campaign's, else --name; nothing for the campaign of a
    testbench without a program."""
    if program is None:
        return "" if name == NO_PROGRAM else f"--name {name}"
    return ui.shown(program) if name == program.stem else f"--name {name}"


def _discard(out_dir: Path) -> None:
    for old in out_dir.glob("results.db*"):
        old.unlink()
