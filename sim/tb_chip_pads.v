// Static pad configuration of the assembled netlist, read through the conb tie cells: the 13 input pads (gpio_in[36..48]) must be enabled as inputs
// (oeb = 1, input buffer on), the 10 output pads (gpio_out[49..58]) must drive (oeb = 0). Run by gls_chip.sh against the same netlists as the functional test.
`timescale 1ns/1ps
module tb_chip_pads;
  reg [62:0] gpio_in = 63'd0;
  wire [62:0] gpio_out, gpio_oeb, gpio_inp_dis;
  supply1 vdd; supply0 gnd;
  double_wide_openframe_project_wrapper chip (
    .por_l(1'b1), .porb_h(1'b1), .porb_l(1'b1), .resetb_h(1'b1), .resetb_l(1'b1),
    .vssd1(gnd), .vccd1(vdd), .vddio(), .vssio(), .vccd(), .vssd(), .vdda(), .vssa(), .vdda1(), .vssa1(), .vdda2(), .vssa2(), .vccd2(), .vssd2(),
    .analog_io(), .analog_noesd_io(), .gpio_analog_en(), .gpio_analog_pol(), .gpio_analog_sel(), .gpio_dm0(), .gpio_dm1(), .gpio_dm2(),
    .gpio_holdover(), .gpio_ib_mode_sel(), .gpio_in(gpio_in), .gpio_in_h({63{1'b1}}), .gpio_inp_dis(gpio_inp_dis),
    .gpio_loopback_one({63{1'b1}}), .gpio_loopback_zero(63'd0), .gpio_oeb(gpio_oeb), .gpio_out(gpio_out),
    .gpio_slow_sel(), .gpio_vtrip_sel(), .mask_rev(32'd0));
  integer p, bad = 0;
  initial begin
    #10;
    for (p = 36; p <= 48; p = p + 1) if (gpio_oeb[p] !== 1'b1 || gpio_inp_dis[p] !== 1'b0) begin bad = bad + 1; $display("input pad %0d: oeb=%b inp_dis=%b", p, gpio_oeb[p], gpio_inp_dis[p]); end
    for (p = 49; p <= 58; p = p + 1) if (gpio_oeb[p] !== 1'b0) begin bad = bad + 1; $display("output pad %0d: oeb=%b", p, gpio_oeb[p]); end
    if (bad == 0) $display("PADS PASSED"); else $display("PADS FAILED %0d", bad);
    $finish;
  end
endmodule
