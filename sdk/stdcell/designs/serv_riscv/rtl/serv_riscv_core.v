/*
 * serv_riscv_core.v : Clean ASIC top-level wrapper around upstream olofk/serv
 * (serv_top + serv_rf_ram_if) for full DC + ICC2 + PT + VCS + Calibre RTL-to-GDS flow.
 *
 * Upstream source: https://github.com/olofk/serv (commit f200eb2ed7b69ac1c6b8eddd47654522aeee5ce8)
 * License: ISC (see LICENSE)
 */
`default_nettype none

module serv_riscv_core (
    input  wire        clk,
    input  wire        i_rst,
    input  wire        i_timer_irq,

    // Wishbone Instruction Bus
    output wire [31:0] o_ibus_adr,
    output wire        o_ibus_cyc,
    input  wire [31:0] i_ibus_rdt,
    input  wire        i_ibus_ack,

    // Wishbone Data Bus
    output wire [31:0] o_dbus_adr,
    output wire [31:0] o_dbus_dat,
    output wire [3:0]  o_dbus_sel,
    output wire        o_dbus_we,
    output wire        o_dbus_cyc,
    input  wire [31:0] i_dbus_rdt,
    input  wire        i_dbus_ack,

    // External 2-bit-wide Register File SRAM interface (36 regs x 32b / 2b = 576 entries -> 10-bit addr)
    output wire [9:0]  o_rf_waddr,
    output wire [1:0]  o_rf_wdata,
    output wire        o_rf_wen,
    output wire [9:0]  o_rf_raddr,
    output wire        o_rf_ren,
    input  wire [1:0]  i_rf_rdata
);
    localparam integer WITH_CSR = 1;
    localparam integer RF_WIDTH = 2;
    localparam integer CSR_REGS = WITH_CSR * 4;

    wire       rf_wreq;
    wire       rf_rreq;
    wire [5:0] wreg0;
    wire [5:0] wreg1;
    wire       wen0;
    wire       wen1;
    wire       wdata0;
    wire       wdata1;
    wire [5:0] rreg0;
    wire [5:0] rreg1;
    wire       rf_ready;
    wire       rdata0;
    wire       rdata1;

    serv_rf_ram_if #(
        .width          (RF_WIDTH),
        .W              (1),
        .reset_strategy ("MINI"),
        .csr_regs       (CSR_REGS)
    ) u_rf_ram_if (
        .i_clk    (clk),
        .i_rst    (i_rst),
        .i_wreq   (rf_wreq),
        .i_rreq   (rf_rreq),
        .o_ready  (rf_ready),
        .i_wreg0  (wreg0),
        .i_wreg1  (wreg1),
        .i_wen0   (wen0),
        .i_wen1   (wen1),
        .i_wdata0 (wdata0),
        .i_wdata1 (wdata1),
        .i_rreg0  (rreg0),
        .i_rreg1  (rreg1),
        .o_rdata0 (rdata0),
        .o_rdata1 (rdata1),
        .o_waddr  (o_rf_waddr),
        .o_wdata  (o_rf_wdata),
        .o_wen    (o_rf_wen),
        .o_raddr  (o_rf_raddr),
        .o_ren    (o_rf_ren),
        .i_rdata  (i_rf_rdata)
    );

    serv_top #(
        .RESET_PC       (32'h0000_0000),
        .PRE_REGISTER   (1),
        .RESET_STRATEGY ("MINI"),
        .WITH_CSR       (WITH_CSR),
        .DEBUG          (1'b0),
        .MDU            (1'b0),
        .COMPRESSED     (1'b0),
        .ALIGN          (1'b0),
        .W              (1)
    ) u_cpu (
        .clk          (clk),
        .i_rst        (i_rst),
        .i_timer_irq  (i_timer_irq),
        .o_rf_rreq    (rf_rreq),
        .o_rf_wreq    (rf_wreq),
        .i_rf_ready   (rf_ready),
        .o_wreg0      (wreg0),
        .o_wreg1      (wreg1),
        .o_wen0       (wen0),
        .o_wen1       (wen1),
        .o_wdata0     (wdata0),
        .o_wdata1     (wdata1),
        .o_rreg0      (rreg0),
        .o_rreg1      (rreg1),
        .i_rdata0     (rdata0),
        .i_rdata1     (rdata1),
        .o_ibus_adr   (o_ibus_adr),
        .o_ibus_cyc   (o_ibus_cyc),
        .i_ibus_rdt   (i_ibus_rdt),
        .i_ibus_ack   (i_ibus_ack),
        .o_dbus_adr   (o_dbus_adr),
        .o_dbus_dat   (o_dbus_dat),
        .o_dbus_sel   (o_dbus_sel),
        .o_dbus_we    (o_dbus_we),
        .o_dbus_cyc   (o_dbus_cyc),
        .i_dbus_rdt   (i_dbus_rdt),
        .i_dbus_ack   (i_dbus_ack),
        .o_ext_funct3 (),
        .i_ext_ready  (1'b0),
        .i_ext_rd     (32'd0),
        .o_ext_rs1    (),
        .o_ext_rs2    (),
        .o_mdu_valid  ()
    );
endmodule
`default_nettype wire
