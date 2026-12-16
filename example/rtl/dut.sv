// Copyright faultgrade contributors.
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0

// The design as it is used: calc with the input that never changes tied off.
//
// The analysis takes this module for the whole world the design lives in. An
// input tied to a constant here is one the system never moves, so a fault that
// shows only when it moves has no effect. What is a port can do anything.

module dut (
  input  logic        clk_i,
  input  logic        rst_ni,
  input  logic        cmd_valid_i,
  output logic        cmd_ready_o,
  input  logic [31:0] cmd_i,
  output logic        res_valid_o,
  output logic [15:0] res_o
);

  calc u_calc (
    .clk_i, .rst_ni, .saturate_i (1'b0),
    .cmd_valid_i, .cmd_ready_o, .cmd_i, .res_valid_o, .res_o
  );

endmodule
