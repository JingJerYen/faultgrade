# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""The source files of the design, and how each tool is told about them.

Three tools read the sources: Verilator, Yosys (through its slang frontend)
and pyslang. Each has ideas of its own about a file list, such as what a path
in it is relative to. So the list is taken apart here, once, and every tool
gets the same files with absolute paths.

What a file list may have, one or more to a line:

    path/to/file.sv         a source file
    +incdir+dir[+dir ...]   directories of included files
    -y dir                  a directory modules are looked for in, by name
    -v file                 a file modules are looked for in
    +libext+.sv[+.v ...]    the endings tried in those directories
    +define+NAME[=VALUE]    a macro
    -f file, -F file        another file list
    // ..., # ...           a comment

Paths are relative to the file list they are in. `${NAME}` is the value of an
environment variable.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

_VARIABLE = re.compile(r"\$\{(\w+)\}|\$(\w+)")


def expand(text: str, where: str) -> str:
    """`text` with the environment variables in it replaced."""
    def value(m: re.Match) -> str:
        name = m[1] or m[2]
        if name not in os.environ:
            raise RuntimeError(f"{where} uses ${{{name}}}, which is not set in the environment")
        return os.environ[name]
    return _VARIABLE.sub(value, text)


@dataclass
class Sources:
    files: list[Path] = field(default_factory=list)
    incdirs: list[Path] = field(default_factory=list)
    libdirs: list[Path] = field(default_factory=list)
    libfiles: list[Path] = field(default_factory=list)
    libexts: list[str] = field(default_factory=list)
    defines: list[str] = field(default_factory=list)

    def write(self, path: Path) -> Path:
        """The same as a file list that all three tools read alike."""
        lines = [f"+define+{d}" for d in self.defines]
        lines += [f"+incdir+{d}" for d in self.incdirs]
        lines += [str(f) for f in self.files]
        lines += [f"-y {d}" for d in self.libdirs]
        lines += [f"-v {f}" for f in self.libfiles]
        if self.libexts:
            lines.append("+libext" + "".join(f"+{e}" for e in self.libexts))
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(lines) + "\n"
        # Left alone if it is the same: what was built from it is still good.
        if not path.exists() or path.read_text() != text:
            path.write_text(text)
        return path

    def as_verilator(self) -> Sources:
        """For the other tools: with the macro Verilator defines by itself, so
        that they read the same code."""
        return replace(self, defines=["VERILATOR=1", *self.defines])

    def all_dirs(self) -> list[Path]:
        """Every directory a source may come from."""
        own = [f.parent for f in [*self.files, *self.libfiles]]
        return list(dict.fromkeys([*own, *self.incdirs, *self.libdirs]))

    def moved(self, to) -> Sources:
        """The same list with `to` applied to every path."""
        return replace(self, **{k: [to(p) for p in getattr(self, k)]
                                for k in ("files", "incdirs", "libdirs", "libfiles")})


def _words(path: Path) -> list[str]:
    words = []
    for line in path.read_text().splitlines():
        for word in expand(line.split("//")[0], str(path)).split():
            if word.startswith("#"):
                break
            words.append(word)
    return words


def read(path: Path, into: Sources | None = None) -> Sources:
    """Read a file list."""
    src = into or Sources()
    if not path.is_file():
        raise RuntimeError(f"no file list at {path}")

    def at(name: str) -> Path:
        return Path(os.path.normpath(path.parent / name))

    words = iter(_words(path))
    for word in words:
        if word in ("-y", "-v", "-f", "-F"):
            name = next(words, None)
            if name is None:
                raise RuntimeError(f"{path}: {word} needs a path")
            if word == "-y":
                src.libdirs.append(at(name))
            elif word == "-v":
                src.libfiles.append(at(name))
            else:
                read(at(name), src)
        elif word.startswith("+incdir+"):
            src.incdirs += [at(d) for d in word.split("+")[2:] if d]
        elif word.startswith("+libext+"):
            src.libexts += [e for e in word.split("+")[2:] if e]
        elif word.startswith("+define+"):
            src.defines += [d for d in word.split("+")[2:] if d]
        elif word[0] in "+-":
            raise RuntimeError(f"{path}: {word} is not known here, see doc/config.md")
        else:
            src.files.append(at(word))
    return src
