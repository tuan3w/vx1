// The assembled chip seen through its pads, with the ports of the RTL sa_wrap, so tb_sa_wrap.v and tb_bringup-style benches run unchanged.
// DUT: double_wide_openframe_project_wrapper (the top netlist of tools/integrate/chip_nets.py: three macros, the clock tree, the tie cells) with the
// behavioural array behind its sa_array stub (sa_array_pg.v). Pad map, from the top netlist: gpio_in[48] clk, [47] cmd_valid, [46:44] cmd[0..2],
// [43:36] din[0..7]; gpio_out[49+k] dout[k], [57] dout_valid, [58] busy; resetb_l rst_n. Every other input is tied low, the frame inputs high.
module sa_wrap #(parameter R = 47, parameter C = 76, parameter K = 32) (
    input  wire       clk, rst_n,
    input  wire       cmd_valid,
    input  wire [2:0] cmd,
    input  wire [7:0] din,
    output wire [7:0] dout,
    output wire       dout_valid,
    output wire       busy);
  supply1 vdd; supply0 gnd;       // the cell models with power pins output x unless VPWR / VGND are driven
  reg  [62:0] gpio_in;
  wire [62:0] gpio_out, gpio_oeb, gpio_inp_dis;
  always @* begin
    gpio_in = 63'd0;
    gpio_in[48] = clk; gpio_in[47] = cmd_valid;
    gpio_in[46] = cmd[0]; gpio_in[45] = cmd[1]; gpio_in[44] = cmd[2];
    gpio_in[43] = din[0]; gpio_in[42] = din[1]; gpio_in[41] = din[2]; gpio_in[40] = din[3];
    gpio_in[39] = din[4]; gpio_in[38] = din[5]; gpio_in[37] = din[6]; gpio_in[36] = din[7];
  end
  assign dout = gpio_out[56:49];
  assign dout_valid = gpio_out[57];
  assign busy = gpio_out[58];
  double_wide_openframe_project_wrapper chip (
    .por_l(1'b1), .porb_h(1'b1), .porb_l(1'b1), .resetb_h(rst_n), .resetb_l(rst_n),
    .vssd1(gnd), .vccd1(vdd), .vddio(), .vssio(), .vccd(), .vssd(), .vdda(), .vssa(), .vdda1(), .vssa1(), .vdda2(), .vssa2(), .vccd2(), .vssd2(),
    .analog_io(), .analog_noesd_io(), .gpio_analog_en(), .gpio_analog_pol(), .gpio_analog_sel(), .gpio_dm0(), .gpio_dm1(), .gpio_dm2(),
    .gpio_holdover(), .gpio_ib_mode_sel(), .gpio_in(gpio_in), .gpio_in_h({63{1'b1}}), .gpio_inp_dis(gpio_inp_dis),
    .gpio_loopback_one({63{1'b1}}), .gpio_loopback_zero(63'd0), .gpio_oeb(gpio_oeb), .gpio_out(gpio_out),
    .gpio_slow_sel(), .gpio_vtrip_sel(), .mask_rev(32'd0));
endmodule
