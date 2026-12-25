`timescale 1ns/1ps

module tb_serv_riscv;
    reg         clk;
    reg         i_rst;
    wire        i_timer_irq = 1'b0;

    // Wishbone Instruction Bus
    wire [31:0] ibus_adr;
    wire        ibus_cyc;
    reg  [31:0] ibus_rdt;
    reg         ibus_ack;

    // Wishbone Data Bus
    wire [31:0] dbus_adr;
    wire [31:0] dbus_dat;
    wire [3:0]  dbus_sel;
    wire        dbus_we;
    wire        dbus_cyc;
    reg  [31:0] dbus_rdt;
    reg         dbus_ack;

    // Register File SRAM Interface
    wire [9:0]  rf_waddr;
    wire [1:0]  rf_wdata;
    wire        rf_wen;
    wire [9:0]  rf_raddr;
    wire        rf_ren;
    wire [1:0]  rf_rdata;

    // Model realistic 100 ps external Wishbone slave & SRAM clock-to-Q delay
    // (strictly within SDC input_delay [min=50 ps, max=300 ps]) to prevent zero-delay TB
    // vs post-CTS clock-tree latency hold races during SDF back-annotated simulation.
    wire [31:0] ibus_rdt_d;
    wire        ibus_ack_d;
    wire [31:0] dbus_rdt_d;
    wire        dbus_ack_d;
    wire [1:0]  rf_rdata_d;

`ifndef CLK_HALF_NS
  `define CLK_HALF_NS 1.0
`endif
`ifndef TB_IO_DELAY_NS
  `define TB_IO_DELAY_NS 0.100
`endif
`ifndef RV32I_HEX_FILE
  `define RV32I_HEX_FILE "rv32i_test.hex"
`endif

    assign #(`TB_IO_DELAY_NS) ibus_rdt_d = ibus_rdt;
    assign #(`TB_IO_DELAY_NS) ibus_ack_d = ibus_ack;
    assign #(`TB_IO_DELAY_NS) dbus_rdt_d = dbus_rdt;
    assign #(`TB_IO_DELAY_NS) dbus_ack_d = dbus_ack;
    assign #(`TB_IO_DELAY_NS) rf_rdata_d = rf_rdata;

    serv_riscv_core dut (
        .clk         (clk),
        .i_rst       (i_rst),
        .i_timer_irq (i_timer_irq),
        .o_ibus_adr  (ibus_adr),
        .o_ibus_cyc  (ibus_cyc),
        .i_ibus_rdt  (ibus_rdt_d),
        .i_ibus_ack  (ibus_ack_d),
        .o_dbus_adr  (dbus_adr),
        .o_dbus_dat  (dbus_dat),
        .o_dbus_sel  (dbus_sel),
        .o_dbus_we   (dbus_we),
        .o_dbus_cyc  (dbus_cyc),
        .i_dbus_rdt  (dbus_rdt_d),
        .i_dbus_ack  (dbus_ack_d),
        .o_rf_waddr  (rf_waddr),
        .o_rf_wdata  (rf_wdata),
        .o_rf_wen    (rf_wen),
        .o_rf_raddr  (rf_raddr),
        .o_rf_ren    (rf_ren),
        .i_rf_rdata  (rf_rdata_d)
    );

    // External 2-bit-wide Register File SRAM (576 x 2b = 36 x 32b RV32I + 4 CSR regs)
    serv_rf_ram #(
        .width    (2),
        .csr_regs (4)
    ) u_rf_ram (
        .i_clk   (clk),
        .i_waddr (rf_waddr),
        .i_wdata (rf_wdata),
        .i_wen   (rf_wen),
        .i_raddr (rf_raddr),
        .i_ren   (rf_ren),
        .o_rdata (rf_rdata)
    );

`ifdef SDF_FILE
    initial begin
        $sdf_annotate(`SDF_FILE, dut);
    end
`endif

    // Parameterized clock (2 * CLK_HALF_NS period)
    initial clk = 1'b0;
    always #(`CLK_HALF_NS) clk = ~clk;

    // Unified 256-word (1 KB) Instruction + Data Wishbone Memory
    reg [31:0] mem [0:255];
    integer i;
    initial begin
        for (i = 0; i < 256; i = i + 1)
            mem[i] = 32'h0000_0013; // NOP
        $readmemh(`RV32I_HEX_FILE, mem);
    end

    // Wishbone Instruction Bus slave (1-cycle ack)
    always @(posedge clk) begin
        if (i_rst) begin
            ibus_ack <= 1'b0;
            ibus_rdt <= 32'h0000_0013;
        end else begin
            ibus_ack <= ibus_cyc & ~ibus_ack;
            if (ibus_cyc & ~ibus_ack)
                ibus_rdt <= mem[ibus_adr[9:2]];
        end
    end

    // Wishbone Data Bus slave (1-cycle ack) + completion sentinel monitor
    integer cyc_cnt;
    integer errs;
    integer exp_fib [0:9];
    integer k;

    initial begin
        exp_fib[0] = 1;  exp_fib[1] = 1;  exp_fib[2] = 2;  exp_fib[3] = 3;  exp_fib[4] = 5;
        exp_fib[5] = 8;  exp_fib[6] = 13; exp_fib[7] = 21; exp_fib[8] = 34; exp_fib[9] = 55;
    end

    always @(posedge clk) begin
        if (i_rst) begin
            dbus_ack <= 1'b0;
            dbus_rdt <= 32'h0;
            cyc_cnt  <= 0;
        end else begin
            cyc_cnt  <= cyc_cnt + 1;
            dbus_ack <= dbus_cyc & ~dbus_ack;
            if (dbus_cyc & ~dbus_ack) begin
                if (dbus_we) begin
                    if (dbus_sel[0]) mem[dbus_adr[9:2]][ 7: 0] <= dbus_dat[ 7: 0];
                    if (dbus_sel[1]) mem[dbus_adr[9:2]][15: 8] <= dbus_dat[15: 8];
                    if (dbus_sel[2]) mem[dbus_adr[9:2]][23:16] <= dbus_dat[23:16];
                    if (dbus_sel[3]) mem[dbus_adr[9:2]][31:24] <= dbus_dat[31:24];

                    if (dbus_adr == 32'h0000_01FC && dbus_dat == 32'hCAFE_BABE) begin
                        errs = 0;
                        $display("[SERV] Magic completion sentinel 0xCAFEBABE received at cycle %0d!", cyc_cnt);
                        if (mem[32'h128 >> 2] !== 32'h0000_00C5) begin
                            $display("FAIL ALU test: got %h exp 000000c5", mem[32'h128 >> 2]);
                            errs = errs + 1;
                        end
                        if (mem[32'h12C >> 2] !== 32'h0000_0041) begin
                            $display("FAIL Shift/Cmp test: got %h exp 00000041", mem[32'h12C >> 2]);
                            errs = errs + 1;
                        end
                        if (mem[32'h130 >> 2] !== 32'h0000_0018) begin
                            $display("FAIL JAL/JALR subroutine test: got %h exp 00000018", mem[32'h130 >> 2]);
                            errs = errs + 1;
                        end
                        if (mem[32'h134 >> 2] !== 32'h1234_5678) begin
                            $display("FAIL LUI/ADDI 32b const test: got %h exp 12345678", mem[32'h134 >> 2]);
                            errs = errs + 1;
                        end
                        for (k = 0; k < 10; k = k + 1) begin
                            if (mem[(32'h100 >> 2) + k] !== exp_fib[k]) begin
                                $display("FAIL fib(%0d): got %0d exp %0d", k + 1, mem[(32'h100 >> 2) + k], exp_fib[k]);
                                errs = errs + 1;
                            end
                        end
                        if (mem[32'h138 >> 2] !== 32'd143) begin
                            $display("FAIL fib sum (LW loop): got %0d exp 143", mem[32'h138 >> 2]);
                            errs = errs + 1;
                        end

                        if (errs == 0) begin
                            $display("[SERV] Verified: ALU=0xC5, Shift/Cmp=0x41, JAL/JALR=24, LUI=0x12345678, Fib(1..10)=[1..55], Sum=143");
                            $display("ALL RV32I SERV TESTS PASSED");
                            $finish;
                        end else begin
                            $display("SERV RV32I FAILED WITH %0d ERRORS", errs);
                            $finish(1);
                        end
                    end
                end else begin
                    dbus_rdt <= mem[dbus_adr[9:2]];
                end
            end
            if (cyc_cnt > 40000) begin
                $display("FAIL: SERV timeout after 40000 cycles (ibus_adr=%h)", ibus_adr);
                $finish(1);
            end
        end
    end

    initial begin
        i_rst = 1'b1;
        repeat (16) @(negedge clk);
        i_rst = 1'b0;
    end
endmodule
