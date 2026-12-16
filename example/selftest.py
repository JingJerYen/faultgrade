#!/usr/bin/env python3
# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0
"""Write the self-test of the example: selftest.py <file>.

The expected signatures come from the model below, not from a simulation, so
the fault-free run is a check of the design as well.
"""

import sys

LOAD, ADD, SUB, AND, XOR, SHL, MUL, READ = range(8)
INJECT, DONE = 0x80000000, 0xF0000000


class Program:
    def __init__(self):
        self.words = [INJECT]
        self.regs = [0] * 4
        self.signature = 0

    def do(self, op, rd=0, ra=0, rb=0, value=0):
        self.words.append(op << 28 | rd << 24 | ra << 20 | rb << 16 | value)
        a, b = self.regs[ra], value if op == LOAD else self.regs[rb]
        result = {LOAD: b, ADD: a + b, SUB: a - b, AND: a & b, XOR: a ^ b, SHL: a << (b & 15),
                  MUL: a * b, READ: a}[op] & 0xFFFF
        if op != READ:
            self.regs[rd] = result
        feedback = (self.signature & 0x80200003).bit_count() & 1
        self.signature = ((self.signature << 1 | feedback) & 0xFFFFFFFF) ^ result

    def test(self, number, body):
        self.words.append(0x90000000 | number)
        self.signature = 0xFFFFFFFF
        body(self)
        self.words += [0xA0000000, self.signature]


def registers(p):
    """Every bit of every register at 0 and at 1, each register with a value of its own."""
    for values in ([0x5555, 0x3333, 0x0F0F, 0x00FF], [0xAAAA, 0xCCCC, 0xF0F0, 0xFF00]):
        for r, v in enumerate(values):
            p.do(LOAD, rd=r, value=v)
        for r in range(4):
            p.do(READ, ra=r)


def arithmetic(p):
    for a, b in ((0x5555, 0xAAAA), (0xFFFF, 0x0001), (0x1234, 0xEDCB), (0x8001, 0x7FFF)):
        p.do(LOAD, rd=0, value=a)
        p.do(LOAD, rd=1, value=b)
        for op in (ADD, SUB, AND, XOR):
            p.do(op, rd=2, ra=0, rb=1)
            p.do(op, rd=3, ra=1, rb=2)
    for distance in (1, 2, 4, 8, 15):
        p.do(LOAD, rd=1, value=distance)
        p.do(SHL, rd=2, ra=0, rb=1)


def multiply(p):
    for a, b in ((0xFFFF, 0xFFFF), (0x5555, 0x0003), (0xAAAB, 0x8001)):
        p.do(LOAD, rd=0, value=a)
        p.do(LOAD, rd=1, value=b)
        p.do(MUL, rd=2, ra=0, rb=1)
        p.do(READ, ra=2)


def main():
    p = Program()
    for number, body in enumerate((registers, arithmetic, multiply), 1):
        p.test(number, body)
    p.words.append(DONE)
    with open(sys.argv[1], "w") as f:
        f.writelines(f"{w:08x}\n" for w in p.words)


if __name__ == "__main__":
    main()
