// Copyright faultgrade contributors.
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0

// The testbench, which is also what runs the self-test: it feeds the design
// the commands of a program, folds every answer into a signature and compares
// that with the expected one at the end of each test.
//
// The program is a file of 32-bit words, made by selftest.py. A word is a
// command for the design, or one of these for the testbench:
//
//   8000_0000         from here on there may be a fault
//   9000_00nn         test nn begins
//   a000_0000 and a   the test ends; the next word is its signature
//   f000_0000         all tests are done
//
// Any other word with its top bit set is a mistake in the program, and stops
// the simulation. Nothing here raises a trap, so a run of the example ends
// with a pass, a failure or a timeout, never with StatusTrap.

module tb
  import faultgrade_pkg::*;
(
  input  logic        clk_i,
  input  logic        rst_ni,
  output logic [17:0] obs_o
);

  logic [31:0] program_mem [1024];

  initial begin
    string file;
    if (!$value$plusargs("program=%s", file)) $fatal(1, "no +program=");
    $readmemh(file, program_mem);
  end

  logic [9:0]  pc_q;
  logic [31:0] word, signature_q;
  logic        waiting_q;  // for the answer to the last command
  logic        cmd_valid, cmd_ready, res_valid;
  logic [15:0] res;

  assign word      = program_mem[pc_q];
  assign cmd_valid = rst_ni & ~word[31] & ~waiting_q;

  dut u_dut (
    .clk_i, .rst_ni,
    .cmd_valid_i (cmd_valid), .cmd_ready_o (cmd_ready), .cmd_i (word),
    .res_valid_o (res_valid), .res_o (res)
  );

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      pc_q        <= '0;
      waiting_q   <= 1'b0;
      signature_q <= '1;
    end else if (waiting_q) begin
      if (res_valid) begin
        waiting_q   <= 1'b0;
        signature_q <= {signature_q[30:0], ^(signature_q & 32'h8020_0003)} ^ {16'b0, res};
      end
    end else if (!word[31]) begin
      if (cmd_ready) begin
        pc_q      <= pc_q + 1;
        waiting_q <= 1'b1;
      end
    end else begin
      pc_q <= pc_q + 1;
      case (word[31:28])
        4'h8: faultgrade_status(StatusInject);
        4'h9: begin
          faultgrade_test(word & 32'hff);
          signature_q <= '1;
        end
        4'ha: begin
          pc_q <= pc_q + 2;
          faultgrade_value(signature_q);
          faultgrade_result(signature_q ^ program_mem[pc_q + 1]);
          if (signature_q != program_mem[pc_q + 1]) faultgrade_status(StatusFail);
        end
        4'hf: faultgrade_status(StatusPass);
        default: $fatal(1, "not a word of the testbench: %h", word);
      endcase
    end
  end

  // What the world around the design sees. A result counts only while it is
  // valid: nobody reads it otherwise.
  assign obs_o = {cmd_ready, res_valid, res_valid ? res : 16'b0};

endmodule
