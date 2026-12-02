# 测试结果

验证日期：2026-11-16（Asia/Shanghai）。本地环境：Windows、Python 3.14.7，模拟器和测试仅使用标准库。课程 CI 配置使用 Python 3.12，本次未触发远程 CI。

## 课程原有评测

命令：`python test.py --bin "python cpu.py"`

结果：**21 / 21 通过，Base Score 60.00 / 60.00**。完整输出见 [course-tests.txt](course-tests.txt)。该分数是原评测脚本的基础分，不代表含答辩在内的最终课程成绩。

逐指令比较 CC、MEM、PC、REG、STAT 的完整 JSON 轨迹。原有 test.py、test/、answer/ 均未修改，未硬编码任何程序结果。

## 补充边界测试

命令：`python -m unittest discover -s tests -v`

结果：**23 个测试方法通过**，内部使用 subTest 覆盖多个输入。完整输出见 [boundary-tests.txt](boundary-tests.txt)。

覆盖内容：加减法溢出与逻辑运算、64位截断、小端立即数和访存、所有条件码组合下的跳转/传送、无效指令/功能码/寄存器组合、取指截断、内存末端、未对齐访问、负位移、栈指针回绕、pushq/popq 的 rsp 特例、调用返回以及异常快照。

测试数量与程序数量不是同一单位；测试通过只说明已运行输入上的结果符合断言，不代表形式化证明或性能结论。

## 标准答案中的异常约定

在 `test/prog10.yo` 中，rsp=0 时的 pushq 产生 ADR。`answer/prog10.json` 第3个快照要求 PC=12、STAT=3、rsp=-8。初次实现若遇到访存异常立即跳过写回，将得到 rsp=0，与该答案不同。

最终遵循原框架的“访存 → 写回 → 检查 STAT”顺序。越界写不修改内存，PC 不前进，寄存器仍可能改变；越界读返回0并可能写回目标寄存器。此行为不属于精确异常回滚，补充测试对此有专门断言。标准答案保持不变。

## 演示验证

命令：`python examples/run_demo.py`

结果：7个状态快照，最终 rax=13、rsp=0x100、STAT=HLT。call 写入 MEM[0xf8]=0x027，ret 返回后该内存值保留。完整输出见 [demo-trace.txt](demo-trace.txt)。PPT第10页依据这份真实轨迹制作。
