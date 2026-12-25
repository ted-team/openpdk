# 最小开源 RISC-V 处理器核选型与 `olofk/serv` 集成说明

## 1. 候选最小开源 RV32I 处理器核对比

| 候选核 | 架构特点 | 标准单元规模（典型 ASIC） | 寄存器堆实现 | 代码形态与许可证 | 选型结论 |
|---|---|---:|---|---|---|
| **`olofk/serv` (`serv_top` + `serv_rf_ram_if`)** | 全球公认最小 **Bit-Serial（1-bit 位串行）RV32I + Zicsr** 内核，完整 Wishbone I/D 总线与中断支持 | **~800–1,300 单元**（含 `rf_ram_if`） | 外部 2-bit 宽 SRAM 接口（标准 ASIC 架构，无需 1024 个触发器） | 纯 Verilog-2001，**ISC License** | **选用（最小、纯可综合、业界标杆）** |
| `FemtoRV32 Quark` | 32 位多周期标量 RV32I | ~2,500–3,500 单元（含 32×32 DFF 寄存器堆） | 内部 1024 DFF 或外部 RAM | 单文件 Verilog，BSD-3 | 规模约 3× SERV |
| `PicoRV32` | 32 位多周期 RV32I（可选 M/C 扩展） | ~3,500–5,000 单元 | 内部 1024 DFF | 单文件 Verilog，ISC | 规模约 4× SERV |

**选型结论**：采用获奖开源最小 RISC-V 处理器核 **[`olofk/serv`](https://github.com/olofk/serv)**（commit `f200eb2ed7b69ac1c6b8eddd47654522aeee5ce8`，ISC 许可），封装为 [rtl/serv_riscv_core.v](rtl/serv_riscv_core.v)（实例化官方未修改 `serv_top` + `serv_rf_ram_if`，开启 `WITH_CSR=1`、`RESET_STRATEGY="MINI"`、`RF_WIDTH=2`）。

## 2. 自检 RV32I 机器码测试程序与验证平台

由 [scripts/gen_rv32i_prog.py](../../scripts/gen_rv32i_prog.py) 汇编生成 53 条标准 RV32I 机器码（[tb/rv32i_test.hex](tb/rv32i_test.hex)），覆盖：
1. **算术逻辑**：`ADDI`, `ADD`, `SUB`, `XORI`（结果校验 `mem[0x128] == 0xC5`）；
2. **移位与有/无符号比较**：`SLLI`, `SRLI`, `OR`, `SLT`, `SLTU`（结果校验 `mem[0x12C] == 0x41`）；
3. **子程序调用与返回**：`JAL` / `JALR` 调用 `sub_add2(7, 5) = 24`（结果校验 `mem[0x130] == 0x18`）；
4. **32 位大立即数**：`LUI` + `ADDI` 拼接 `0x12345678`（结果校验 `mem[0x134] == 0x12345678`）；
5. **循环分支与访存（Fibonacci 1..10）**：通过 `BNE`/`SW` 将 `fib(1)..fib(10) = [1, 1, 2, 3, 5, 8, 13, 21, 34, 55]` 依次写入 `0x100..0x124`，再通过 `LW` 循环读回累加并校验 `sum == 143 (0x8F)`；
6. **完成标志**：向 `0x1FC` 写入 `0xCAFEBABE` 触发 [tb/tb_serv_riscv.v](tb/tb_serv_riscv.v) 全量自动核对并输出 `ALL RV32I SERV TESTS PASSED`。
