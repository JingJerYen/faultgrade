# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""How the steps put what they did on the screen: one numbered line each,
the label, a row of dots and the outcome."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

WIDTH = 40   # where the outcome starts
_open = False  # a label waits for its outcome
_log = None    # the log of `faultgrade run`, while it runs
_details = ""  # what the step on screen printed, for the log after its line


class _Tee:
    """A stream that is also written to the log."""

    def __init__(self, stream):
        self.stream = stream

    def write(self, text: str) -> int:
        self.stream.write(text)
        if _log:
            _log.write(text)
        return len(text)

    def flush(self) -> None:
        self.stream.flush()
        if _log:
            _log.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


@contextlib.contextmanager
def logged_to(path: Path, first: str):
    """Everything on the screen also goes to `path`, and what a step prints
    there besides (details()) under its line. An error ends it as well."""
    global _log
    path.parent.mkdir(parents=True, exist_ok=True)
    out, err = sys.stdout, sys.stderr
    with open(path, "w") as f:
        f.write(first + "\n\n")
        _log = f
        sys.stdout, sys.stderr = _Tee(out), _Tee(err)
        try:
            yield
        except RuntimeError as e:
            close()
            f.write(f"error: {e}\n")
            raise
        finally:
            _flush_details()
            sys.stdout, sys.stderr = out, err
            _log = None


@contextlib.contextmanager
def details():
    """What is printed in here goes to the log only, under the line of the
    step, rather than on the screen."""
    import io
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            yield
    finally:
        global _details
        _details += buf.getvalue()


def _flush_details() -> None:
    global _details
    if _log and _details.strip():
        _log.write("".join(f"    | {line}\n" for line in _details.rstrip().splitlines()))
    _details = ""


def label(text: str, indent: int = 0) -> str:
    lead = " " * indent + text + " "
    return f"{lead:.<{WIDTH}} "


def step(text: str, outcome: str, indent: int = 0) -> None:
    close()
    print(label(text, indent) + outcome, flush=True)


def begin(text: str, indent: int = 0) -> None:
    """The label of a step that takes a while; end() puts its outcome after."""
    global _open
    close()
    print(label(text, indent), end="", flush=True)
    _open = True


def end(outcome: str) -> None:
    global _open
    print(outcome, flush=True)
    _open = False
    _flush_details()


def failed() -> None:
    """End a label that is still waiting with FAILED."""
    if _open:
        end("FAILED")


def close() -> None:
    """End a label that is still waiting, so that what comes next, an error
    say, starts on a line of its own."""
    global _open
    if _open:
        print(flush=True)
        _open = False
        _flush_details()


def note(text: str, indent: int = 3) -> None:
    close()
    print(" " * indent + text, flush=True)


def warn(text: str) -> None:
    close()
    print(f"warning: {text}", file=sys.stderr, flush=True)


def shown(path: Path) -> str:
    """A path as short as it can be put: from the working directory if it is in there."""
    try:
        return str(path.resolve().relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f} s"
    m, s = divmod(round(seconds), 60)
    return f"{m} min {s} s" if m < 60 else f"{m // 60} h {m % 60} min"
