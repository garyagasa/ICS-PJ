"""Run the presentation example and print a compact trace (no dependencies)."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the original JSON trace")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "cpu.py")],
        input=(root / "examples" / "demo.yo").read_text(encoding="utf-8"),
        text=True, capture_output=True, check=True, timeout=5,
    )
    states = json.loads(result.stdout)
    if args.json:
        print(result.stdout, end="")
        return
    print("step  PC(next)  rax  rdx  rsp    MEM[0xf8]  ZF SF OF  STAT")
    for index, state in enumerate(states, 1):
        reg, cc = state["REG"], state["CC"]
        print(f"{index:4d}  0x{state['PC']:03x}     {reg['rax']:3d}  {reg['rdx']:3d}  "
              f"0x{reg['rsp']:03x}  {state['MEM'].get('248', 0):9d}  "
              f"{cc['ZF']:2d} {cc['SF']:2d} {cc['OF']:2d}  {state['STAT']:4d}")
    assert states[-1]["REG"]["rax"] == 13
    assert states[-1]["REG"]["rsp"] == 0x100
    assert states[-1]["STAT"] == 2
    print("Verified: rax=13, rsp restored to 0x100, STAT=HLT.")


if __name__ == "__main__":
    main()
