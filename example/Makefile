# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0

# Both flows from start to report: make -C example rtl, make -C example gate,
# and then the workbook: make -C example fmeda. All but the first need Yosys; the
# first leaves the analysis of faults without effect out if YOSYS is not set.

PYTHON  ?= python3
ifdef YOSYS
export YOSYS
endif
FG      := PYTHONPATH=.. $(PYTHON) -m faultgrade
PROGRAM := build/selftest.hex

.PHONY: rtl gate fmeda clean
rtl: $(PROGRAM)
	$(FG) faults
	$(if $(YOSYS),$(FG) waive)
	$(FG) build
	$(FG) run $(PROGRAM)
	$(FG) report --name selftest

gate: $(PROGRAM)
	$(FG) build --golden
	$(FG) gate netlist
	$(FG) gate faults
	$(FG) gate build
	$(FG) gate run $(PROGRAM)
	$(FG) gate report --name selftest

fmeda:
	$(FG) gate fmeda --name selftest

$(PROGRAM): selftest.py
	@mkdir -p build
	$(PYTHON) selftest.py $@

clean:
	rm -rf build
