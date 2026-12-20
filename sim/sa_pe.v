// Output-stationary INT8 PE: 24-bit accumulator, column drain shift, no per-PE reset on pass regs.
module sa_pe(input clk, input rst_n, input clear, input drain,
  input signed [7:0] act_in, input signed [7:0] w_in, input signed [23:0] psum_up,
  output reg signed [7:0] act_out, output reg signed [7:0] w_out, output reg signed [23:0] psum);
  wire signed [15:0] prod = act_in * w_in;
  always @(posedge clk) begin
    act_out <= act_in; w_out <= w_in;
    if (!rst_n || clear) psum <= 24'd0;
    else if (drain) psum <= psum_up;
    else psum <= psum + {{8{prod[15]}}, prod};
  end
endmodule
