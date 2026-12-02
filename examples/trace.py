"""逐条显示任意 .yo 程序的执行过程，并标出控制流（跳转 / 调用 / 返回）。

用法:
    python examples/trace.py test/abs-asum-jmp.yo
    python examples/trace.py test/asumr.yo --regs rax,rsi,rbx,rsp

模拟器本身就是 cpu.py 里的 Y86Simulator；本脚本只负责把它的状态轨迹
排版成便于讲解的表格。若 answer/ 下有同名标准答案，会顺带逐步比对。
"""
import argparse
import contextlib
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cpu import Y86Simulator  # noqa: E402

# icode -> 指令长度（字节）
LENGTH = {0: 1, 1: 1, 2: 2, 3: 10, 4: 10, 5: 10, 6: 2, 7: 9, 8: 9, 9: 1, 10: 2, 11: 2}
STAT_NAME = {1: "AOK", 2: "HLT", 3: "ADR", 4: "INS"}


def parse_listing(path):
    """从 .yo 的注释列中取出每个地址对应的汇编文本和标号。"""
    asm, labels = {}, {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "|" not in line:
            continue
        left, right = line.split("|", 1)
        m = re.match(r"\s*0x([0-9a-fA-F]+):\s*([0-9a-fA-F]*)", left)
        if not m:
            continue
        addr, code = int(m.group(1), 16), m.group(2)
        text = right.split("#", 1)[0].strip()
        lm = re.match(r"(\w+):\s*(.*)", text)
        if lm:
            labels.setdefault(addr, lm.group(1))
            text = lm.group(2).strip()
        if code and text and not text.startswith("."):
            asm[addr] = " ".join(text.split())
    return asm, labels


def wpad(text, width):
    """按终端显示宽度补空格（中文占两格）。"""
    w = sum(2 if ord(c) > 0x2E80 else 1 for c in text)
    return text + " " * max(0, width - w)


def hx(v):
    return hex(v & (2**64 - 1))


def colw(reg):
    return 16 if reg == "rax" else 8


def name(addr, labels):
    return f"{labels[addr]}(0x{addr:03x})" if addr in labels else f"0x{addr:03x}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("yo", type=Path, help=".yo 程序路径")
    ap.add_argument("--regs", default="rax,rdi,rsi,rsp", help="要显示的寄存器，逗号分隔")
    args = ap.parse_args()
    regs = args.regs.split(",")

    sim = Y86Simulator()
    with args.yo.open(encoding="utf-8") as f:
        sim.load_program(f)
    code_bytes = bytes(sim.memory)          # 执行前的内存，用于识别每步的 icode
    with contextlib.redirect_stdout(io.StringIO()) as raw:
        sim.run()
    states = json.loads(raw.getvalue())
    asm, labels = parse_listing(args.yo)

    head = f"{'#':>3}  " + wpad("地址", 6) + wpad("指令", 28) + "".join(f"{r:>{colw(r)}}" for r in regs) + "  ZF SF OF  " + "控制流"
    print(head)
    print("-" * (14 + 28 + sum(colw(x) for x in regs) + 22))
    pc, flow, loops = 0, [], {}
    for i, st in enumerate(states, 1):
        icode = code_bytes[pc] >> 4 if pc < len(code_bytes) else -1
        nxt, fall = st["PC"], pc + LENGTH.get(icode, 1)
        note = ""
        if st["STAT"] != 1:
            note = f"停机 STAT={st['STAT']} {STAT_NAME.get(st['STAT'], '')}"
        elif icode == 7:
            if nxt != fall:
                note = f"跳转 → {name(nxt, labels)}"
                flow.append((pc, nxt, asm.get(pc, "").split()[0]))
                loops[nxt] = loops.get(nxt, 0) + 1
            else:
                note = "条件不成立，顺序执行"
        elif icode == 8:
            note = f"调用 → {name(nxt, labels)}"
            flow.append((pc, nxt, "call"))
        elif icode == 9:
            note = f"返回 → 0x{nxt:03x}"
            flow.append((pc, nxt, "ret"))
        r = st["REG"]
        vals = "".join(f"{hx(r[x]):>{colw(x)}}" for x in regs)
        cc = st["CC"]
        lab = (labels[pc] + ":") if pc in labels else ""
        print(f"{i:>3}  {pc:03x}   {(lab + ' ' + asm.get(pc, '?')).strip():<28}{vals}"
              f"   {cc['ZF']}  {cc['SF']}  {cc['OF']}  {note}")
        pc = nxt

    print()
    print(f"共执行 {len(states)} 条指令，最终 STAT={states[-1]['STAT']}"
          f"（{STAT_NAME.get(states[-1]['STAT'], '?')}），rax = {states[-1]['REG']['rax']}"
          f" = {hex(states[-1]['REG']['rax'] & (2**64 - 1))}")
    print("控制转移：" + "；".join(f"{a:03x}→{b:03x}({k})" for a, b, k in flow))

    answer = ROOT / "answer" / (args.yo.stem + ".json")
    if answer.exists():
        ok = json.loads(answer.read_text(encoding="utf-8")) == states
        print(f"与 {answer.relative_to(ROOT)} 逐步比对：{'全部一致' if ok else '存在差异'}")


if __name__ == "__main__":
    main()
