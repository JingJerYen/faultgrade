// Copyright faultgrade contributors.
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0

// What a testbench calls to tell the simulator how the self-test is going.
//
// A testbench has exactly three ports, and reports through these functions;
// doc/testbench.md has the whole contract.
//
//   module tb (input logic clk_i, input logic rst_ni, output logic [N-1:0] obs_o);
//
// Call the functions from a clocked block, at the rising edge of clk_i.

package faultgrade_pkg;

  // The values of faultgrade_status. Any other value ends the run without a
  // result.
  //
  // They are ASCII words, any two of which differ in at least 8 bits, for a
  // status that comes from the design with the fault in it, as it does when
  // the design is a processor that runs the self-test: one stuck bit on the
  // way does not turn a failure into a pass. A word that is one bit away from
  // a value is taken to be that value.
  localparam logic [31:0] StatusInject = 32'h494e4a54;  // "INJT": the fault may go in from here on
  localparam logic [31:0] StatusPass   = 32'h50415353;  // "PASS": the self-test passed; ends the run
  localparam logic [31:0] StatusFail   = 32'h4641494c;  // "FAIL": it found something; ends the run
  localparam logic [31:0] StatusTrap   = 32'h54524150;  // "TRAP": the design itself raised an error;
                                                        // ends the run

  import "DPI-C" function void faultgrade_status(input int unsigned word);

  // The test the next result belongs to, as a number of its own, not 0.
  import "DPI-C" function void faultgrade_test(input int unsigned id);

  // The result of that test: 0 if it passed, anything else if not.
  import "DPI-C" function void faultgrade_result(input int unsigned value);

  // A word to keep with the outcome of the run: a signature, the cause of a trap.
  import "DPI-C" function void faultgrade_value(input int unsigned value);

  // A character of the program's own output.
  import "DPI-C" function void faultgrade_char(input int unsigned code);

  // Ends the run, without a result if no status was given.
  import "DPI-C" function void faultgrade_stop();

endpackage
