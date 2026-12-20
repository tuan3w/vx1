// Self-checking test of sa_wrap against a behavioural matrix product: two K-chunks accumulated, drained, cleared, a second tile.
`timescale 1ns/1ps
module tb_sa_wrap;
  parameter R = 3, C = 4, K = 5;
  reg clk = 0, rst_n = 0, cmd_valid = 0; reg [2:0] cmd = 0; reg [7:0] din = 0;
  wire [7:0] dout; wire dout_valid, busy;
  sa_wrap #(.R(R), .C(C), .K(K)) dut (.clk(clk), .rst_n(rst_n), .cmd_valid(cmd_valid), .cmd(cmd), .din(din), .dout(dout), .dout_valid(dout_valid), .busy(busy));
  always #5 clk = ~clk;

  reg signed [7:0] A [0:R-1][0:K-1];
  reg signed [7:0] B [0:K-1][0:C-1];
  reg signed [23:0] acc [0:R-1][0:C-1];
  integer errors = 0, i, j, k, t;

  task send(input [2:0] c, input [7:0] d);
    begin @(negedge clk); cmd_valid = 1; cmd = c; din = d; @(negedge clk); cmd_valid = 0; end
  endtask
  task wait_idle; begin repeat (2) @(negedge clk); while (busy) @(negedge clk); end endtask

  task chunk;  // random A, B; load; run; add to the golden
    begin
      for (i = 0; i < R; i = i + 1) for (k = 0; k < K; k = k + 1) A[i][k] = $random;
      for (k = 0; k < K; k = k + 1) for (j = 0; j < C; j = j + 1) B[k][j] = $random;
      send(1, 0);
      for (i = 0; i < R; i = i + 1) for (k = 0; k < K; k = k + 1) send(2, A[i][k]);
      send(1, 0);
      for (j = 0; j < C; j = j + 1) for (k = 0; k < K; k = k + 1) send(3, B[k][j]);
      send(4, 0); wait_idle;
      for (i = 0; i < R; i = i + 1) for (j = 0; j < C; j = j + 1) for (k = 0; k < K; k = k + 1) acc[i][j] = acc[i][j] + A[i][k] * B[k][j];
    end
  endtask

  reg [23:0] got;
  task read_all;  // R READs: bottom row first
    integer r, n;
    begin
      for (r = R - 1; r >= 0; r = r - 1) begin
        send(5, 0);
        n = 0;
        while (n < 3 * C) begin
          @(posedge clk); #1;
          if (dout_valid) begin
            if (n % 3 == 0) got = 0;
            got = got | (dout << (8 * (n % 3)));
            if (n % 3 == 2 && got !== acc[r][n / 3]) begin errors = errors + 1; $display("MISMATCH row %0d col %0d got %0d want %0d", r, n / 3, $signed(got), acc[r][n / 3]); if ($test$plusargs("failfast")) begin $display("FAILED %0d", errors); $finish; end end
            n = n + 1;
          end
        end
        wait_idle;
      end
    end
  endtask

  initial begin
    repeat (4) @(negedge clk); rst_n = 1;
    for (t = 0; t < 2; t = t + 1) begin
      for (i = 0; i < R; i = i + 1) for (j = 0; j < C; j = j + 1) acc[i][j] = 0;
      send(6, 0); wait_idle;
      chunk; chunk;           // two K-chunks accumulate without a clear in between
      read_all;
    end
    if (errors == 0) $display("PASSED"); else $display("FAILED %0d", errors);
    $finish;
  end
  initial begin #2000000; $display("TIMEOUT"); $fatal; end
endmodule
