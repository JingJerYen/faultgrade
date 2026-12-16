// Copyright faultgrade contributors.
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0

// The operations of calc that take no time.

module calc_alu (
  input  logic [2:0]  op_i,
  input  logic [15:0] a_i,
  input  logic [15:0] b_i,
  input  logic        saturate_i,  // a sum that does not fit is the largest number
  output logic [15:0] result_o
);

  logic [16:0] sum;
  assign sum = {1'b0, a_i} + {1'b0, b_i};

  always_comb begin
    unique case (op_i)
      3'd0:    result_o = b_i;
      3'd1:    result_o = (saturate_i && sum[16]) ? 16'hffff : sum[15:0];
      3'd2:    result_o = a_i - b_i;
      3'd3:    result_o = a_i & b_i;
      3'd4:    result_o = a_i ^ b_i;
      3'd5:    result_o = a_i << b_i[3:0];
      default: result_o = '0;
    endcase
  end

endmodule
