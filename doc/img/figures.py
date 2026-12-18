# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Draw the figures of the documentation: python3 doc/img/figures.py doc/img"""
import sys
from pathlib import Path

OUT = Path(sys.argv[1])

# Colour sets: fill, stroke, title, subtitle.
PURPLE = ("#EEEDFE", "#534AB7", "#3C3489", "#534AB7")
TEAL = ("#E1F5EE", "#0F6E56", "#085041", "#0F6E56")
CORAL = ("#FAECE7", "#993C1D", "#712B13", "#993C1D")
GRAY = ("#F3F3F3", "#5E5E5E", "#2C2C2C", "#5E5E5E")
LINE = "#5E5E5E"

HEAD = """<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">
<title>{title}</title>
<style>
text{{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif}}
.th{{font-size:14px;font-weight:600}}
.ts{{font-size:12px}}
.cap{{font-size:12px;fill:#5E5E5E}}
.mono{{font-family:ui-monospace,"SF Mono",Menlo,Consolas,monospace;font-size:13px;fill:#2C2C2C}}
</style>
<defs><marker id="a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M2 1L8 5L2 9" fill="none" stroke="{line}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></marker></defs>
<rect width="{w}" height="{h}" fill="#FFFFFF"/>
"""


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Fig:
    def __init__(self, w, h, title):
        self.parts = [HEAD.format(w=w, h=h, title=esc(title), line=LINE)]

    def add(self, s):
        self.parts.append(s)

    def box(self, x, y, w, h, title, sub=None, col=PURPLE, dash=False, rx=8):
        fill, stroke, tc, sc = col
        d = ' stroke-dasharray="5 4"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="1"{d}/>')
        cx = x + w / 2
        if sub is None:
            self.add(f'<text class="th" x="{cx}" y="{y + h / 2}" text-anchor="middle" '
                     f'dominant-baseline="central" fill="{tc}">{esc(title)}</text>')
        else:
            self.add(f'<text class="th" x="{cx}" y="{y + h / 2 - 9}" text-anchor="middle" '
                     f'dominant-baseline="central" fill="{tc}">{esc(title)}</text>')
            self.add(f'<text class="ts" x="{cx}" y="{y + h / 2 + 11}" text-anchor="middle" '
                     f'dominant-baseline="central" fill="{sc}">{esc(sub)}</text>')

    def region(self, x, y, w, h, col, rx=12):
        fill, stroke, _, _ = col
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="1"/>')

    def text(self, x, y, s, cls="ts", anchor="start", fill="#2C2C2C"):
        self.add(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}" '
                 f'dominant-baseline="central" fill="{fill}">{esc(s)}</text>')

    def arrow(self, *pts, dash=False):
        d = "M" + " L".join(f"{x} {y}" for x, y in pts)
        da = ' stroke-dasharray="5 4"' if dash else ""
        self.add(f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1.2"{da} '
                 f'marker-end="url(#a)"/>')

    def line(self, x1, y1, x2, y2, width=1.2, dash=False, color=LINE):
        da = ' stroke-dasharray="3 3"' if dash else ""
        self.add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
                 f'stroke-width="{width}"{da}/>')

    def save(self, name):
        self.parts.append("</svg>\n")
        (OUT / name).write_text("\n".join(self.parts))


def logo():
    s = """<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 64 64" role="img">
<title>faultgrade</title>
<rect x="2" y="2" width="60" height="60" rx="14" fill="#E6F1FB"/>
<g stroke="#878787" stroke-width="2.5" stroke-linecap="round">
<line x1="10" y1="22" x2="18" y2="22"/><line x1="10" y1="32" x2="18" y2="32"/><line x1="10" y1="42" x2="18" y2="42"/>
<line x1="46" y1="22" x2="54" y2="22"/><line x1="46" y1="42" x2="54" y2="42"/>
<line x1="22" y1="10" x2="22" y2="18"/><line x1="32" y1="10" x2="32" y2="18"/><line x1="42" y1="10" x2="42" y2="18"/>
<line x1="22" y1="46" x2="22" y2="54"/><line x1="32" y1="46" x2="32" y2="54"/><line x1="42" y1="46" x2="42" y2="54"/>
</g>
<line x1="46" y1="32" x2="56" y2="32" stroke="#D85A30" stroke-width="3.5" stroke-linecap="round"/>
<rect x="18" y="18" width="28" height="28" rx="4" fill="#0C447C"/>
<text x="32" y="37" text-anchor="middle" font-family="ui-monospace,Menlo,Consolas,monospace" font-size="13" font-weight="600" fill="#E6F1FB">fg</text>
</svg>
"""
    (OUT / "logo.svg").write_text(s)


def overview():
    f = Fig(880, 320, "faultgrade: the RTL flow and the gate-level flow")
    c = [20 + i * 144 for i in range(6)]
    w, h = 120, 56
    f.text(164, 34, "RTL flow, faultgrade run: a fault is one bit of a signal", "cap",
           fill="#5E5E5E")
    y1 = 48
    f.box(c[0], y1, w, h, "Your project", "RTL, testbench", GRAY)
    f.box(c[1], y1, w, h, "faults", "every signal bit")
    f.box(c[2], y1, w, h, "build", "Verilator models")
    f.box(c[3], y1, w, h, "campaign", "a sim per fault")
    f.box(c[4], y1, w, h, "report", "coverage by unit", TEAL)
    for i in range(4):
        f.arrow((c[i] + w, y1 + h / 2), (c[i + 1] - 2, y1 + h / 2))
    y2 = 136
    f.box(c[1], y2, w, h, "waive", "optional, Yosys", GRAY, dash=True)
    f.arrow((c[1] + w / 2, y1 + h), (c[1] + w / 2, y2 - 2))
    f.arrow((c[1] + w, y2 + h / 2), (c[4] + w / 2, y2 + h / 2), (c[4] + w / 2, y1 + h + 2),
            dash=True)
    f.text(164, 222, "Gate flow, faultgrade run --gate: a fault is one pin of a cell", "cap",
           fill="#5E5E5E")
    y3 = 236
    f.box(c[0], y3, w, h, "gate netlist", "Yosys synthesis")
    f.box(c[1], y3, w, h, "gate faults", "every cell pin")
    f.box(c[2], y3, w, h, "gate build", "Verilator models")
    f.box(c[3], y3, w, h, "gate campaign", "a sim per fault")
    f.box(c[4], y3, w, h, "gate report", "by instance", TEAL)
    f.box(c[5], y3, w, h, "gate fmeda", "a workbook", TEAL)
    for i in range(5):
        f.arrow((c[i] + w, y3 + h / 2), (c[i + 1] - 2, y3 + h / 2))
    f.arrow((c[0] + w / 2, y1 + h), (c[0] + w / 2, y3 - 2))
    f.save("overview.svg")


def simulator():
    f = Fig(680, 530, "Inside one simulator")
    f.add('<rect x="40" y="40" width="600" height="350" rx="20" fill="none" stroke="#878787" '
          'stroke-width="1" stroke-dasharray="6 4"/>')
    f.text(60, 64, "One simulator: build/sim/<group>/Vfaultgrade", "th")
    f.region(60, 90, 200, 280, PURPLE)
    f.text(160, 114, "driver.cpp", "th", "middle", PURPLE[2])
    f.text(160, 134, "the same for every project", "ts", "middle", PURPLE[3])
    for i, s in enumerate(["Clock and reset", "Force one bit (VPI)", "Read it back",
                           "Compare obs_o", "Monitor model", "Print FG lines"]):
        f.text(80, 176 + 30 * i, s, "ts", fill=PURPLE[2])
    f.region(380, 90, 240, 280, TEAL)
    f.text(500, 114, "Testbench", "th", "middle", TEAL[2])
    f.text(500, 134, "written for the project", "ts", "middle", TEAL[3])
    f.text(500, 322, "Runs the self-test, reports", "ts", "middle", TEAL[2])
    f.text(500, 342, "with faultgrade_*() calls", "ts", "middle", TEAL[2])
    f.region(400, 160, 200, 130, CORAL, rx=10)
    f.text(500, 198, "Design under test", "th", "middle", CORAL[2])
    f.text(500, 220, "one instance, no parameters", "ts", "middle", CORAL[3])
    f.text(500, 250, "one bit held at 0 or 1", "ts", "middle", CORAL[3])
    f.text(320, 142, "clk_i, rst_ni", "ts", "middle")
    f.arrow((262, 152), (378, 152))
    f.text(320, 196, "VPI force", "ts", "middle")
    f.arrow((262, 206), (398, 206))
    f.text(320, 262, "obs_o", "ts", "middle")
    f.arrow((378, 272), (264, 272))
    f.text(320, 318, "DPI reports", "ts", "middle")
    f.arrow((378, 328), (264, 328))
    f.box(60, 430, 200, 56, "campaign.py", "options in, FG lines out", GRAY)
    f.arrow((130, 428), (130, 374))
    f.arrow((190, 372), (190, 426))
    f.box(320, 430, 180, 56, "results.db", "one row per fault", GRAY)
    f.arrow((260, 458), (318, 458))
    f.save("simulator.svg")


def cycle():
    f = Fig(680, 350, "One clock cycle of a run")
    f.add(f'<polyline points="50,80 340,80 340,40 630,40" fill="none" stroke="#2C2C2C" '
          f'stroke-width="1.5"/>')
    f.text(195, 100, "clk_i = 0: inputs and the fault change", "cap", "middle")
    f.text(485, 100, "clk_i = 1: the design and testbench step", "cap", "middle")
    f.line(340, 40, 340, 300, 1, dash=True, color="#878787")
    x, w, h = 50, 270, 48
    f.box(x, 124, w, h, "1. Set rst_ni", "low in cycles 0 to 3")
    f.box(x, 190, w, h, "2. Force the bit, read it back", "once, when it is due")
    f.box(x, 256, w, h, "3. Hash obs_o", "compare with the golden run")
    f.arrow((x + w / 2, 172), (x + w / 2, 188))
    f.arrow((x + w / 2, 238), (x + w / 2, 254))
    f.region(360, 124, 270, 180, TEAL, rx=8)
    f.text(495, 148, "4. Rising edge", "th", "middle", TEAL[2])
    for i, s in enumerate(["the testbench's clocked blocks run",
                           "and call faultgrade_*()",
                           "INJT: the fault goes in next cycle",
                           "PASS, FAIL, TRAP: last cycle"]):
        f.text(495, 182 + 28 * i, s, "ts", "middle", TEAL[2])
    f.add(f'<rect x="50" y="322" width="12" height="12" rx="2" fill="{PURPLE[0]}" '
          f'stroke="{PURPLE[1]}"/>')
    f.text(70, 328, "driver.cpp", "cap")
    f.add(f'<rect x="160" y="322" width="12" height="12" rx="2" fill="{TEAL[0]}" '
          f'stroke="{TEAL[1]}"/>')
    f.text(180, 328, "testbench", "cap")
    f.save("cycle.svg")


def run():
    f = Fig(680, 270, "One run, cycle by cycle")
    X = lambda c: round(60 + c * 2.8, 1)
    ya = 140
    f.text(60, 30, "What the testbench reports", "cap")
    f.text(60, 246, "What driver.cpp does", "cap")
    f.add(f'<rect x="{X(0)}" y="{ya - 6}" width="{X(4) - X(0)}" height="12" fill="#D1D1D1"/>')
    f.arrow((60, ya), (624, ya))
    f.text(630, ya, "cycle", "cap")
    teal = TEAL[2]
    purple = PURPLE[2]
    # Above: reports.
    for c, label, y, anchor in [(4, "INJT", 104, "start"), (38, "test 1: 0", 104, "middle"),
                                (140, "test 2: 0", 104, "middle"),
                                (193, "test 3: 0x01008006, FAIL", 64, "end")]:
        f.line(X(c), ya, X(c), y + 10, 1, color=TEAL[1])
        f.text(X(c) + (4 if anchor == "end" else 5 if anchor == "start" else 0), y, label, "ts", anchor, teal)
    # Below: what the driver does.
    for c, label, y, anchor in [(0, "reset, cycles 0 to 3", 208, "start"),
                                (5, "force the bit, read it back", 176, "start"),
                                (155, "obs_o first differs", 176, "middle"),
                                (194, "FG END", 208, "end")]:
        f.line(X(c), ya, X(c), y - 10, 1, color=PURPLE[1])
        f.text(X(c) + (6 if anchor == "end" else 5 if anchor == "start" else 0), y, label, "ts", anchor, purple)
    f.save("run.svg")


def campaign():
    f = Fig(680, 500, "A campaign")
    x, w, h = 60, 300, 56
    nx, nw = 390, 260
    steps = [
        (40, "1. Fault-free run", "golden simulator, must pass",
         ["keeps the cycle limit, obs_o", "of every cycle, the tests' order"]),
        (130, "2. Check every simulator", "no fault: must match golden",
         ["one that differs is not used:", "its faults get no result"]),
        (220, "3. One run per fault", "on the simulator of its group",
         ["force through VPI, read back,", "run to the end or the limit"]),
        (310, "4. Classify", "program's and monitor's verdict",
         ["FAIL, TRAP, TIMEOUT: detected", "PASS: undetected"]),
    ]
    for y, t, s, note in steps:
        f.box(x, y, w, h, t, s)
        f.add(f'<rect x="{nx}" y="{y + 4}" width="{nw}" height="48" rx="6" fill="#FFFFFF" '
              f'stroke="#B3B3B3" stroke-dasharray="4 3"/>')
        f.text(nx + 14, y + 19, note[0], "ts")
        f.text(nx + 14, y + 37, note[1], "ts")
        f.line(x + w, y + h / 2, nx, y + h / 2, 1, dash=True, color="#B3B3B3")
    for y in (96, 186, 276):
        f.arrow((x + w / 2, y), (x + w / 2, y + 32))
    f.arrow((x + w / 2, 366), (x + w / 2, 398))
    f.box(x, 400, w, h, "results.db", "a stopped campaign goes on from here", GRAY)
    f.box(nx, 400, nw, h, "faultgrade report", "coverage by unit", TEAL)
    f.arrow((x + w, 428), (nx - 2, 428))
    f.save("campaign.svg")


def gate_pin():
    f = Fig(680, 250, "How a pin of the netlist is made to stick")
    f.text(340, 36, "pin = (net | sa1[i]) & sa0_n[i]", "mono", "middle")
    f.box(40, 80, 130, 56, "Driving cell", "its output net", GRAY)
    f.box(240, 84, 70, 48, "OR", None, PURPLE)
    f.box(380, 84, 70, 48, "AND", None, PURPLE)
    f.box(520, 80, 130, 56, "Next cell", "the pin", GRAY)
    f.arrow((170, 108), (238, 108))
    f.text(204, 98, "net", "ts", "middle")
    f.arrow((310, 108), (378, 108))
    f.arrow((450, 108), (518, 108))
    f.arrow((275, 180), (275, 134))
    f.arrow((415, 180), (415, 134))
    f.text(275, 194, "sa1[i], normally 0", "ts", "middle")
    f.text(415, 194, "sa0_n[i], normally 1", "ts", "middle")
    f.text(340, 228, "Force sa1[i] to 1: stuck at 1. Force sa0_n[i] to 0: stuck at 0.", "cap",
           "middle")
    f.save("gate-pin.svg")


OUT.mkdir(parents=True, exist_ok=True)
for fn in (logo, overview, simulator, cycle, run, campaign, gate_pin):
    fn()
