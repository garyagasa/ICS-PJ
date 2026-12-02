# Y86-64 CPU 模拟器

本项目用 Python 实现 Y86-64 基础指令集模拟器。程序从标准输入读取 `.yo` 机器码，按取指、译码、执行、访存、写回、更新 PC 的顺序执行，每条指令后记录架构状态，最终向标准输出打印 JSON 数组。

这是**按阶段顺序执行的指令级模拟器**。阶段之间通过实例变量传递数据，同一时刻只处理一条指令；没有实现流水线、硬件时钟、冒险处理或周期级性能模型。

## 环境与运行

模拟器与测试仅使用 Python 标准库，无需安装第三方依赖。课程 CI 使用 Python 3.12；本次本地验证的环境及结果见 `docs/test-results.md`。

在仓库根目录运行完整课程评测：

```console
python test.py --bin "python cpu.py"
```

补充边界测试：

```console
python -m unittest discover -s tests -v
```

Windows PowerShell 下运行单个程序：

```powershell
Get-Content test/abs-asum-cmov.yo | python cpu.py
```

Bash 或 Windows CMD 支持输入重定向：

```console
python cpu.py < test/abs-asum-cmov.yo
```

### 现场演示

逐条显示任意 `.yo` 程序的执行过程，并标出每次跳转、调用和返回；若 `answer/` 下有同名标准答案，会顺带逐步比对：

```console
python examples/trace.py test/abs-asum-jmp.yo
python examples/trace.py test/asumr.yo --regs rax,rsi,rbx,rsp
```

`abs-asum-jmp.yo` 求 4 元素数组的绝对值之和（48 条指令，`%rax=0xabcdabcdabcd`），包含两层 `call`/`ret`、`jmp`、循环 `jne` 以及正负两条 `jle` 分支。

另有一个更短的 call/ret 示例：

```console
python examples/run_demo.py
python examples/run_demo.py --json
```

第一条命令显示精简轨迹，第二条显示模拟器原始 JSON。示例先设置 `%rsp=0x100`、`%rax=10`、`%rdx=3`，调用子程序执行 `addq %rdx,%rax`，再返回并停机。最终 `%rax=13`、`%rsp=0x100`、`STAT=HLT`。`call` 把返回地址 `0x27` 写入地址 `0xf8`；`ret` 读回该地址并恢复栈指针，不清空栈内存。

## 项目结构

```text
cpu.py                  模拟器、.yo 解析器和 JSON 输出
test.py                 课程原始逐状态严格比对脚本
test/                   课程原始 .yo 程序（21 个）
answer/                 课程原始标准快照（21 份）
tests/test_cpu.py       新增的边界与异常测试
examples/demo.yo        call/ret 加法演示
examples/run_demo.py    可跨平台运行的演示入口
examples/trace.py       任意 .yo 程序的逐步轨迹与控制流
docs/                   测试记录、演讲稿和答辩问答
```

## 指令与架构状态

支持以下基础指令：

- 数据传送：`irmovq`、`rrmovq`、`rmmovq`、`mrmovq`。
- 条件传送：`cmovle`、`cmovl`、`cmove`、`cmovne`、`cmovge`、`cmovg`。
- 算术逻辑：`addq`、`subq`、`andq`、`xorq`。
- 分支跳转：`jmp`、`jle`、`jl`、`je`、`jne`、`jge`、`jg`。
- 函数与栈：`call`、`ret`、`pushq`、`popq`。
- 系统控制：`halt`、`nop`。

模拟器包含 15 个通用寄存器、程序计数器 PC、条件码 ZF/SF/OF、状态码 STAT，以及默认 8192 字节内存。`RNONE=15` 代表不存在的寄存器，不是通用寄存器。初始 PC 和寄存器为 0，初始条件码为 `ZF=1, SF=0, OF=0`。

状态码为 `AOK=1`（正常执行）、`HLT=2`（停机）、`ADR=3`（访问越界）、`INS=4`（非法编码）。

## 六阶段实现

1. **Fetch / 取指**：从 PC 读取 `icode:ifun`，检查指令及功能码；按需读取寄存器字节和 8 字节立即数，计算顺序地址 `valP`。立即数采用小端序。
2. **Decode / 译码**：选择 `srcA/srcB` 并读取 `valA/valB`。栈操作隐式读取 `%rsp`；未使用的源读取为 0。
3. **Execute / 执行**：完成算术、位运算、有效地址或栈指针计算，产生 `valE`。只有 OPq 更新条件码；条件跳转和条件传送共享 `check_cond`。
4. **Memory / 访存**：写操作包括 `rmmovq/pushq/call`，读操作包括 `mrmovq/popq/ret`。`call` 存储 `valP`；`popq/ret` 从旧栈顶读取。
5. **Write Back / 写回**：先把 `valE` 写入 `dstE`，再把 `valM` 写入 `dstM`。条件传送仅在条件成立时写回。访存异常后的写回遵循课程框架，详见下节。
6. **Update PC / 更新 PC**：`call` 跳到 `valC`，`ret` 跳到 `valM`，条件成立的 `jXX` 跳到 `valC`，其余指令采用 `valP`。异常时不更新 PC。

### 关键语义

- **64 位运算**：内部寄存器值保留 64 位位模式，计算结果按模 `2^64` 截断。JSON 中寄存器和内存字以有符号补码整数显示。
- **减法顺序**：`subq rA,rB` 计算 `R[rB] - R[rA]`，结果写入 `rB`。
- **条件码**：ZF 表示截断后结果为 0，SF 是结果最高位；加减法 OF 根据有符号结果是否超出 `[-2^63, 2^63-1]` 判定，逻辑运算清除 OF。
- **有符号条件**：令 `L=SF xor OF`，则 `le=L or ZF`、`l=L`、`e=ZF`、`ne=not ZF`、`ge=not L`、`g=not L and not ZF`。
- **栈语义**：压栈先减 8 再写入；出栈从旧 `%rsp` 取数，再加 8。`pushq %rsp` 写入旧栈指针；`popq %rsp` 最终由内存读出的值覆盖加 8 的结果。
- **停机**：`halt` 在取指阶段停机，PC 留在 halt 地址。

### 课程异常语义与标准答案证据

这里保留原始框架的执行次序：`memory_stage → write_back → 检查 STAT`。越界访问设置 ADR，越界写不会部分修改内存；但访存异常后仍执行该指令的寄存器写回，随后停止，故障 PC 保持不变。越界读返回 0，因此相应目标寄存器也可能被写成 0。这**不属于精确异常回滚**。

具体证据：`test/prog10.yo` 在 `%rsp=0` 时执行 `pushq`，`answer/prog10.json` 第三个快照要求 `PC=12`、`STAT=3`、`rsp=-8`。若在访存失败后立即跳过写回，就会与课程标准答案不一致。本实现遵循该现有标准，并通过补充测试固定这一行为；未修改标准答案。若后续课程明确要求精确异常，应同时重新确认这一规范差异。

## JSON 快照与测试

每个快照包含 `CC`、`MEM`、`PC`、`REG`、`STAT`。正常指令的快照记录更新后的 PC；停机或异常也记录一个最终快照。不额外输出执行前的初始快照。

`MEM` 以 8 字节对齐地址为键，仅输出非零的 64 位内存字；键为十进制字符串，值为有符号整数。内存中的代码和数据统一记录，因此 `MEM` 并不只是程序主动写入的数据。

课程评测逐项严格比较**整条执行轨迹**，包括中间寄存器、内存、PC、条件码和状态。保留原始 `test.py`、`test/` 和 `answer/`，未更改标准答案或降低评测要求。

本次课程评测为 **21/21 通过，基础分 60/60**，补充 unittest 测试为 **23 个测试方法全部通过**。真实结果与日志见 `docs/test-results.md`、`docs/boundary-tests.txt`。补充测试是原有评测之外的独立验证，不计入课程脚本的基础分。

## 已知限制

- 只支持列出的基础指令，没有扩展指令、汇编器、缓存、流水线或操作系统模型。
- `.yo` 输入应为合法课程机器码文件；沿用的解析器不是完整的恶意输入验证器，未校验负装载地址，超出内存末端的数据会被忽略。
- 默认内存固定为 8 KiB，代码和数据共享内存；未设置可执行权限或代码段保护。自定义内存容量应使用正的 8 字节整数倍，以兼容快照输出。
- 主循环没有指令数上限，死循环程序不会自行结束；课程评测和演示入口分别用子进程超时防护。
- 执行轨迹全部保存在内存中，且每步扫描内存生成快照；长程序会消耗较多时间与内存。本项目未进行性能基准测量。
- 访存异常后的寄存器写回遵循课程标准快照，不提供精确异常回滚。

## 汇报与提交

汇报要求见 `docs/要求.md`（四个环节，控制在 8 分钟内）。演示文稿单独提交到 E-Learning，不放在仓库中；本地生成在 `output/`（已被 `.gitignore` 忽略）。

- [逐页讲稿、演示步骤与常见问答](docs/答辩讲稿与问答.md)：与课件演讲者备注内容一致。
- 现场演示：`python examples/trace.py test/abs-asum-jmp.yo`。
- [测试结果与异常语义说明](docs/test-results.md)。

课程要求将仓库链接提交至 E-Learning，演示文稿单独提交到另一个作业。本次工作仅准备本地材料，不自动推送仓库或提交平台。
