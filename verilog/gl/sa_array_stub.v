module sa_array (VDD, VSS, clk, rst_n, clear, drain, act_west, w_north, psum_south);
 inout VDD;
 inout VSS;
 input clk;
 input rst_n;
 input clear;
 input drain;
 input [375:0] act_west;
 input [607:0] w_north;
 output [1823:0] psum_south;
endmodule
