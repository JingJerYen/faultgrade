# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0

# Both flows from start to report: make -C example rtl, make -C example gate.
# The gate-level one needs Yosys, and makes the FMEDA workbook if openpyxl is
# there; the RTL one leaves the analysis of faults without effect out without
# Yosys. `make -C example fmeda` makes the workbook again.

PYTHON  ?= python3
ifdef YOSYS
export YOSYS
endif
FG      := PYTHONPATH=.. $(PYTHON) -m faultgrade
PROGRAM := build/selftest.hex

.PHONY: rtl gate fmeda clean
# faultgrade.toml lists the program, so `run` needs no more.
rtl: $(PROGRAM)
	$(FG) run

gate: $(PROGRAM)
	$(FG) run --gate

fmeda:
	$(FG) gate fmeda $(PROGRAM)

$(PROGRAM): selftest.py
	@mkdir -p build
	$(PYTHON) selftest.py $@

clean:
	rm -rf build
