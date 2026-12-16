// Copyright faultgrade contributors.
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0

// A small calculator: four registers, and one command at a time.
//
//   cmd_i   [30:28] operation   0 load, 1 add, 2 subtract, 3 and, 4 exclusive or,
//                               5 shift left, 6 multiply, 7 read
//           [25:24] the register that gets the result, [21:20] and [17:16] the
//           registers of the operands, [15:0] the value to load
//
// Every command is answered with its result.

module calc (
  input  logic        clk_i,
  input  logic        rst_ni,
  input  logic        saturate_i,

  input  logic        cmd_valid_i,
  output logic        cmd_ready_o,
  input  logic [31:0] cmd_i,

  output logic        res_valid_o,
  output logic [15:0] res_o
);

  logic [2:0]  op;
  logic [1:0]  rd, ra, rb;
  logic [15:0] a, b, alu_result, mul_result, result;
  logic        mul, mul_start, mul_busy_q, mul_done, write;
  logic [15:0] regs_q [4];

  assign op = cmd_i[30:28];
  assign rd = cmd_i[25:24];
  assign ra = cmd_i[21:20];
  assign rb = cmd_i[17:16];
  assign a  = regs_q[ra];
  assign b  = (op == 3'd0) ? cmd_i[15:0] : regs_q[rb];

  calc_alu u_alu (
    .op_i (op), .a_i (a), .b_i (b), .saturate_i, .result_o (alu_result)
  );

  calc_mul u_mul (
    .clk_i, .rst_ni, .start_i (mul_start), .a_i (a), .b_i (b),
    .done_o (mul_done), .result_o (mul_result)
  );

  // The command stays at the input until it is taken, which for a
  // multiplication is when its result is there.
  assign mul         = op == 3'd6;
  assign mul_start   = cmd_valid_i & mul & ~mul_busy_q;
  assign cmd_ready_o = mul ? mul_done : 1'b1;
  assign write       = cmd_valid_i & cmd_ready_o & (op != 3'd7);
  assign result      = mul ? mul_result : (op == 3'd7) ? a : alu_result;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      mul_busy_q  <= 1'b0;
      res_valid_o <= 1'b0;
      res_o       <= '0;
      for (int i = 0; i < 4; i++) regs_q[i] <= '0;
    end else begin
      mul_busy_q  <= mul_start | (mul_busy_q & ~mul_done);
      res_valid_o <= cmd_valid_i & cmd_ready_o;
      if (cmd_valid_i & cmd_ready_o) res_o <= result;
      if (write) regs_q[rd] <= result;
    end
  end

endmodule
