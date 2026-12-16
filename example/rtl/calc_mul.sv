// Copyright faultgrade contributors.
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0

// A multiplier that adds one partial product per cycle.

module calc_mul (
  input  logic        clk_i,
  input  logic        rst_ni,
  input  logic        start_i,
  input  logic [15:0] a_i,
  input  logic [15:0] b_i,
  output logic        done_o,
  output logic [15:0] result_o
);

  typedef enum logic [1:0] {Idle, Busy, Done} state_e;

  state_e      state_q;
  logic [3:0]  count_q;
  logic [15:0] a_q, b_q, sum_q;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      state_q <= Idle;
      count_q <= '0;
      a_q     <= '0;
      b_q     <= '0;
      sum_q   <= '0;
    end else begin
      unique case (state_q)
        Idle: if (start_i) begin
          state_q <= Busy;
          count_q <= '0;
          a_q     <= a_i;
          b_q     <= b_i;
          sum_q   <= '0;
        end
        Busy: begin
          if (b_q[0]) sum_q <= sum_q + a_q;
          a_q     <= a_q << 1;
          b_q     <= b_q >> 1;
          count_q <= count_q + 4'd1;
          if (count_q == 4'd15) state_q <= Done;
        end
        default: state_q <= Idle;
      endcase
    end
  end

  assign done_o   = state_q == Done;
  assign result_o = sum_q;

endmodule
