# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""`faultgrade init`: a configuration and a testbench for a design, to start from.

The design is elaborated with pyslang from its top module down, with the
parameters at their defaults. What is taken from it:

  ports   the testbench drives every input with 0 and puts every output
          into obs_o; the clock gets clk_i and the reset rst_ni, inverted
          for one that is active high. The driver has one clock and one
          reset: further ones are tied to those, with a TODO.
  units   the first level below the top that has more than one instance:
          one unit each, and `other` for the rest.

The testbench reads no program: it drives nothing, tells the driver after
reset that a fault may go in, and passes 100 cycles later. So the whole flow
can be tried at once, before there is a test; replacing that part with the
self-test is the next thing to do.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import sources

# clk_i, clk2_i, sys_clk_i, clk_slow_i; rst_ni, rstn, nreset, sys_rst_n. Not
# a name with a word that says it is something else: clk_en_i, reset_vector_i.
_CLOCK = re.compile(r"(^|_)(clk|clock)", re.I)
_RESET = re.compile(r"(^|_)n?(rst|reset)", re.I)
_NOT = {"en", "enable", "sel", "select", "div", "gate", "gated", "cnt", "count", "req", "ack",
        "ok", "valid", "stop", "vector", "vec", "addr", "cause", "value", "val", "done", "info",
        "mode", "cfg", "status", "id"}
# rst_n, rst_ni, rstn, nreset, reset_b, reset_l: active low.
_LOW = re.compile(r"(^n|_ni?$|n$|_b$|_l$)", re.I)
# What the testbench has of its own, which no signal of it may be called.
_TAKEN = {"clk_i", "rst_ni", "obs_o", "cycle_q", "tb", "u_dut"}


@dataclass
class Port:
    name: str
    output: bool
    width: int
    type: str       # as the design declares it, for a comment if not plain logic
    plain: bool     # a logic or bit vector
    signal: str = ""  # its signal in the testbench
    role: str = ""    # clock | reset | extra clock | extra reset | data


def _elaborate(src: sources.Sources, top: str | None, check: bool = True):
    """The design elaborated from `top`, or from every module no other one
    contains; errors are raised only if `check`."""
    import pyslang as ps
    with tempfile.TemporaryDirectory() as tmp:
        flist = src.as_verilator().write(Path(tmp) / "design.f")
        driver = ps.driver.Driver()
        driver.addStandardArgs()
        args = ["slang", "-f", str(flist), *(["--top", top] if top else []), "-Wno-everything"]
        if not (driver.parseCommandLine(" ".join(args)) and driver.processOptions()
                and driver.parseAllSources()):
            raise RuntimeError("pyslang could not read the design")
        comp = driver.createCompilation()
        errors = [d for d in comp.getAllDiagnostics() if d.isError()] if check else []
        if errors:
            text = ps.DiagnosticEngine.reportAll(driver.sourceManager, errors)
            if "interface port" in text:
                text += ("A testbench cannot be made for an interface port; it can for a module "
                         "around the design with plain ports.\n")
            raise RuntimeError(f"the design does not elaborate:\n{text.rstrip()}")
    return comp


def _ports(inst) -> list[Port]:
    import pyslang as ps
    kinds = ps.ast.SymbolKind
    ports = []
    for p in inst.body.portList:
        where = f"port {p.name} of {inst.definition.name}"
        if p.kind == kinds.InterfacePort:
            raise RuntimeError(f"{where} is an interface; the testbench cannot be made for it. "
                               f"A module around the design with plain ports can be.")
        if p.kind != kinds.Port:
            raise RuntimeError(f"{where} is not a plain port ({p.kind.name})")
        if p.direction == ps.ast.ArgumentDirection.InOut:
            raise RuntimeError(f"{where} is an inout, which a fault campaign cannot drive")
        typ = p.type
        if not typ.isIntegral:
            raise RuntimeError(f"{where} is of type {typ}, not a vector of bits")
        canon = typ.canonicalType
        plain = canon.kind in (kinds.ScalarType, kinds.PackedArrayType) and \
            str(canon).split("[")[0].split()[0] in ("logic", "bit", "reg", "wire")
        ports.append(Port(name=p.name, output=p.direction == ps.ast.ArgumentDirection.Out,
                          width=typ.bitstreamWidth, type=str(typ), plain=plain))
    return ports


def _instances(body) -> list:
    """The instances in a module, also those in its generate blocks."""
    import pyslang as ps
    kinds = ps.ast.SymbolKind
    found = []
    for m in body:
        if m.kind == kinds.Instance:
            found.append(m)
        elif m.kind == kinds.GenerateBlock and not m.isUninstantiated:
            found += _instances(m)
        elif m.kind in (kinds.GenerateBlockArray, kinds.InstanceArray):
            for e in m:
                if e.kind == kinds.Instance:
                    found.append(e)
                elif e.kind == kinds.GenerateBlock and not e.isUninstantiated:
                    found += _instances(e)
    return found


def _unit_name(rel: str) -> str:
    last = re.sub(r"\[.*?\]", "", rel.split(".")[-1])
    return re.sub(r"^(u|i|inst)_|_(i|u|inst)$", "", last) or last


def _units(top) -> list[tuple[str, str]]:
    """(name, path below the top) of each unit."""
    strip = len(top.hierarchicalPath) + 1
    inst, below = top, _instances(top.body)
    while len(below) == 1:
        inst, below = below[0], _instances(below[0].body)
    if not below:
        if inst is top:
            return []
        below = [inst]
    rels = [i.hierarchicalPath[strip:] for i in below]
    names = [_unit_name(r) for r in rels]
    if len(set(names)) != len(names):
        # Instances of a generate loop: the name and the indices.
        names = [n + "_".join(re.findall(r"\[(\d+)\]", r)) for n, r in zip(names, rels)]
    if len(set(names)) != len(names):
        names = [re.sub(r"\W+", "_", r).strip("_") for r in rels]
    return list(zip(names, rels))


def _pick(ports: list[Port], pattern: re.Pattern, given: str | None, what: str,
          option: str) -> list[Port]:
    """The ports that are the clock or a reset; the one used first."""
    inputs = [p for p in ports if not p.output and p.width == 1
              and not _NOT & set(p.name.lower().split("_"))]
    if given:
        chosen = [p for p in ports if p.name == given]
        if not chosen:
            raise RuntimeError(f"{option} {given}: the design has no such port")
        if chosen[0].output or chosen[0].width != 1:
            raise RuntimeError(f"{option} {given}: not an input of one bit")
        return chosen + [p for p in inputs if pattern.search(p.name) and p.name != given]
    return [p for p in inputs if pattern.search(p.name)]


def _names(ports: list[Port]) -> None:
    """The testbench's signal for each port: its name without _i, _o."""
    short = {p.name: re.sub(r"_(i|o|ni|no)$", "", p.name) for p in ports}
    count: dict[str, int] = {}
    for s in short.values():
        count[s] = count.get(s, 0) + 1
    names = {p.name for p in ports}
    for p in ports:
        s = short[p.name]
        if count[s] > 1 or s in _TAKEN or (s != p.name and s in names):
            s = p.name
        p.signal = f"dut_{s}" if s in _TAKEN else s


def _decl(p: Port, width: int) -> str:
    vec = f" [{p.width - 1}:0]" if p.width > 1 else ""
    text = f"logic{vec}".ljust(width) + f" {p.signal};"
    return text + (f"  // {p.type} in the design" if not p.plain else "")


def _testbench(module: str, ports: list[Port], tb: str, low: bool | None) -> str:
    inputs = [p for p in ports if not p.output and p.role == "data"]
    outputs = [p for p in ports if p.output]
    obs = sum(p.width for p in outputs)
    w = max([len(f"logic [{p.width - 1}:0]") for p in inputs + outputs] + [5])
    vec = f"[{obs - 1}:0] " if obs > 1 else ""
    pad = " " * len(vec)
    lines = [
        "// Made by `faultgrade init`. doc/testbench.md says what a testbench needs.",
        "",
        f"module {tb}",
        "  import faultgrade_pkg::*;",
        "(",
        f"  input  logic {pad}clk_i,",
        f"  input  logic {pad}rst_ni,",
        f"  output logic {vec}obs_o",
        ");",
        "",
    ]
    if inputs:
        lines.append("  // The inputs of the design: the self-test drives them.")
        lines += [f"  {_decl(p, w)}" for p in inputs]
        lines.append("")
    lines.append("  // The outputs of the design.")
    lines += [f"  {_decl(p, w)}" for p in outputs]
    lines.append("")

    n = max(len(p.name) for p in ports)
    conns = []
    for p in ports:
        if p.role == "clock":
            to, note = "clk_i", ""
        elif p.role == "extra clock":
            to, note = "clk_i", "TODO: the driver has one clock; this one runs with clk_i"
        elif p.role in ("reset", "extra reset"):
            to = "rst_ni" if low else "~rst_ni"
            note = "" if p.role == "reset" else \
                "TODO: the driver has one reset; this one goes with rst_ni"
        else:
            to, note = p.signal, ""
        conns.append((f".{p.name:<{n}} ({to})", note))
    lines.append(f"  {module} u_dut (")
    for i, (text, note) in enumerate(conns):
        comma = "," if i < len(conns) - 1 else ""
        lines.append(f"    {text}{comma}" + (f"  // {note}" if note else ""))
    lines += ["  );", ""]

    lines += [
        "  // What the world around the design sees, compared with the fault-free run",
        "  // in every cycle. All outputs for a start; leave out what nobody reads,",
        "  // such as data while its valid is low, or such faults count as observed.",
    ]
    concat = ", ".join(p.signal for p in outputs)
    if len(outputs) == 1:
        lines.append(f"  assign obs_o = {concat};")
    elif len(concat) < 60:
        lines.append(f"  assign obs_o = {{{concat}}};")
    else:
        lines.append("  assign obs_o = {")
        lines += [f"    {p.signal}" + ("," if i < len(outputs) - 1 else "")
                  for i, p in enumerate(outputs)]
        lines.append("  };")
    lines += [
        "",
        "  // ---- The self-test: replace from here. ----------------------------------",
        "  // This one drives nothing and passes after 100 cycles, so that the flow",
        "  // can be tried before there is a test. Coverage stays near 0 until then.",
    ]
    if inputs:
        m = max(len(p.signal) for p in inputs)
        lines += [f"  assign {p.signal:<{m}} = '0;  // TODO" for p in inputs]
    lines += [
        "",
        "  logic [7:0] cycle_q;",
        "  always_ff @(posedge clk_i or negedge rst_ni) begin",
        "    if (!rst_ni) begin",
        "      cycle_q <= '0;",
        "    end else begin",
        "      cycle_q <= cycle_q + 1;",
        "      if (cycle_q == 0)   faultgrade_status(StatusInject);",
        "      if (cycle_q == 100) faultgrade_status(StatusPass);",
        "    end",
        "  end",
        "",
        "endmodule",
    ]
    return "\n".join(lines) + "\n"


def _toml(files: list[str], flist: str | None, defines: list[str], tb_file: str, tb: str,
          module: str, units: list[tuple[str, str]]) -> str:
    def strings(xs):
        return "[" + ", ".join(f'"{x}"' for x in xs) + "]"
    lines = ["# Made by `faultgrade init`; doc/config.md has every field.", "", "[design]"]
    if files:
        lines.append(f"files = {strings(files)}")
    if flist:
        lines.append(f'flist = "{flist}"')
    if defines:
        lines.append(f"defines = {strings(defines)}")
    lines += [
        f'testbench = ["{tb_file}"]',
        f'top = "{tb}"             # the module of the testbench',
        f'module = "{module}"         # the module of the design under test',
        'instance = "u_dut"     # where it is in the testbench',
        "",
        "[faults]",
        "group_signals = 50     # signals per simulator; fewer make each simulator faster",
    ]
    if units:
        lines += ["", "# What a fault is counted under in the tables: the first prefix that",
                  "# matches. Anything else is counted under `other`."]
        for name, rel in units:
            lines += ["", "[[faults.unit]]", f'name = "{name}"', f'prefix = ["u_dut.{rel}."]']
    lines += [
        "",
        "[campaign]",
        "# The testbench reads no program. One that does gets it as +program=; list",
        "# the programs `faultgrade run` takes when it is given none:",
        '# programs = ["build/selftest.hex"]',
    ]
    return "\n".join(lines) + "\n"


def main(args) -> int:
    from . import config, enumerate as fg_enumerate
    out = args.config.resolve()
    root = out.parent
    tb_path = root / "tb" / "tb.sv"
    for f in (out, tb_path):
        if f.exists() and not args.force:
            raise RuntimeError(f"{_rel(f, Path.cwd())} is there already; --force overwrites it")
    if not args.files and not args.flist:
        raise RuntimeError("which sources: give the files of the design, or -f a file list")

    src = sources.read(args.flist.resolve()) if args.flist else sources.Sources()
    src.files += [f.resolve() for f in args.files]
    src.defines += args.defines
    for f in args.files:
        if not f.is_file():
            raise RuntimeError(f"there is no file {f}")

    args.top = _which_top(src, args)
    comp = _elaborate(src, args.top)
    top = next(i for i in comp.getRoot().topInstances if i.name == args.top)
    ports = _ports(top)
    if not any(p.output for p in ports):
        raise RuntimeError(f"{args.top} has no outputs: nothing a fault does could be seen")

    clocks = _pick(ports, _CLOCK, args.clock, "clock", "--clock")
    if not clocks:
        raise RuntimeError(f"which input of {args.top} is the clock: give it with --clock")
    no_reset = args.reset == "none"
    resets = [] if no_reset else _pick(ports, _RESET, args.reset, "reset", "--reset")
    resets = [p for p in resets if p not in clocks]
    low = None
    if resets:
        low = (args.reset_polarity == "low") if args.reset_polarity else \
            bool(_LOW.search(resets[0].name))
    for p in ports:
        p.role = "data"
    clocks[0].role = "clock"
    for p in clocks[1:]:
        p.role = "extra clock"
    if resets:
        resets[0].role = "reset"
        for p in resets[1:]:
            p.role = "extra reset"
    _names(ports)

    tb = "faultgrade_tb" if args.top == "tb" else "tb"
    units = _units(top)
    tb_path.parent.mkdir(parents=True, exist_ok=True)
    tb_path.write_text(_testbench(args.top, ports, tb, low))

    def rel(p: Path) -> str:
        return _rel(p, root)
    out.write_text(_toml([rel(f) for f in args.files], rel(args.flist.resolve()) if args.flist
                         else None, args.defines, rel(tb_path), tb, args.top, units))

    clock_text = f"clock {clocks[0].name}"
    reset_text = (f", reset {resets[0].name} (active {'low' if low else 'high'})" if resets
                  else ", no reset")
    print(f"Design {args.top}: {len(ports)} ports; {clock_text}{reset_text}")
    for p in clocks[1:]:
        print(f"  {p.name} is another clock: it runs with clk_i (TODO in the testbench)")
    for p in resets[1:]:
        print(f"  {p.name} is another reset: it goes with rst_ni (TODO in the testbench)")
    if units:
        print("Units:  " + ", ".join(f"{n} ({r})" for n, r in units) + ", other")
    else:
        print("Units:  none below the top; every fault is counted under other")
    print(f"Wrote {_rel(out, Path.cwd())}")
    print(f"Wrote {_rel(tb_path, Path.cwd())}: drives nothing yet, passes after 100 cycles")

    cfg = config.load(out, None, [])
    try:
        fg_enumerate._elaborate(cfg)
    except RuntimeError as e:
        raise RuntimeError(f"the testbench does not elaborate with the design; fix "
                           f"{_rel(tb_path, Path.cwd())}:\n{e}") from None
    print("Checked: the testbench elaborates with the design")
    print()
    print("Next: faultgrade run   tries the whole flow; then write the self-test in "
          f"{_rel(tb_path, Path.cwd())}")
    return 0


def _which_top(src: sources.Sources, args) -> str:
    """The module of the design: the one given, else the one no other module
    contains. If that is not clear, the error says what to type."""
    comp = _elaborate(src, None, check=False)
    modules = sorted(d.name for d in comp.getDefinitions()
                     if str(getattr(d, "definitionKind", "Module")).endswith("Module"))
    tops = [i.name for i in comp.getRoot().topInstances]
    if args.top in modules:
        return args.top
    if not modules:
        raise RuntimeError("there is no module in the files given")
    if not args.top and len(tops) == 1:
        return tops[0]
    given = " ".join([*(["-f", str(args.flist)] if args.flist else []),
                      *(str(f) for f in args.files)])
    pick = tops[0] if tops else modules[0]
    usage = f"\n\n    faultgrade init --top {pick} {given}"
    if args.top:
        found = (f"its top module is {pick}" if len(tops) == 1
                 else f"modules that no other one contains: {', '.join(tops)}")
        return _fail(f"there is no module {args.top} in the design; {found}. --top is the "
                     f"module of the design, not of a testbench: init writes the "
                     f"testbench.{usage}")
    return _fail(f"which module is the design: {', '.join(tops)} are each inside no other "
                 f"one.{usage}")


def _fail(text: str) -> str:
    raise RuntimeError(text)


def _rel(path: Path, to: Path) -> str:
    return os.path.relpath(path, to)
