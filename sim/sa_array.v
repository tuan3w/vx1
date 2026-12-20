module sa_array #(parameter R=16, parameter C=16)(input clk, input rst_n, input clear, input drain,
  input [R*8-1:0] act_west, input [C*8-1:0] w_north, output [C*24-1:0] psum_south);
  wire [7:0] a [0:R-1][0:C];
  wire [7:0] w [0:R][0:C-1];
  wire [23:0] p [0:R][0:C-1];
  genvar i,j;
  generate
    for (i=0;i<R;i=i+1) begin: ra assign a[i][0] = act_west[i*8+:8]; end
    for (j=0;j<C;j=j+1) begin: cw assign w[0][j] = w_north[j*8+:8]; assign p[0][j] = 24'd0; assign psum_south[j*24+:24] = p[R][j]; end
    for (i=0;i<R;i=i+1) begin: r
      for (j=0;j<C;j=j+1) begin: c
        sa_pe pe(.clk(clk),.rst_n(rst_n),.clear(clear),.drain(drain),
          .act_in(a[i][j]),.w_in(w[i][j]),.psum_up(p[i][j]),
          .act_out(a[i][j+1]),.w_out(w[i+1][j]),.psum(p[i+1][j]));
      end
    end
  endgenerate
endmodule
