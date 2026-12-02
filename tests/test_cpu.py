"""补充语义与边界测试；原始评测仍由 test.py 独立完成。

运行：python -m unittest discover -s tests -v
异常写回遵循本实验提供的框架及 answer/prog10.json，详见相应测试。
"""
import contextlib
import io
import json
import unittest

from cpu import Y86Simulator, AOK, HLT, ADR, INS, RAX, RCX, RSP


MASK = (1 << 64) - 1
SIGN = 1 << 63


def quad(value):
    return (value & MASK).to_bytes(8, "little")


def irmov(reg, value):
    return bytes((0x30, 0xF0 | reg)) + quad(value)


class SimulatorBoundaryTests(unittest.TestCase):
    def make_sim(self, code, size=256, pc=0):
        sim = Y86Simulator(mem_size=size)
        sim.memory[pc:pc + len(code)] = code
        sim.PC = pc
        return sim

    def run_sim(self, sim):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            sim.run()
        self.assertEqual(json.loads(output.getvalue()), sim.trace)
        return sim

    def test_halt_preserves_pc_and_records_one_terminal_snapshot(self):
        sim = self.run_sim(self.make_sim(b"\x00"))
        self.assertEqual((sim.STAT, sim.PC, len(sim.trace)), (HLT, 0, 1))
        self.assertEqual(set(sim.trace[0]), {"CC", "MEM", "PC", "REG", "STAT"})

    def test_nop_preserves_registers_and_condition_codes(self):
        sim = self.make_sim(b"\x10\x00")
        sim.REG[RAX] = 123
        sim.CC = {"ZF": 0, "SF": 1, "OF": 1}
        self.run_sim(sim)
        self.assertEqual(sim.REG[RAX], 123)
        self.assertEqual(sim.CC, {"ZF": 0, "SF": 1, "OF": 1})
        self.assertEqual([s["PC"] for s in sim.trace], [1, 1])

    def test_immediate_little_endian_and_signed_json(self):
        sim = self.run_sim(self.make_sim(irmov(RAX, -2) + b"\x00"))
        self.assertEqual(sim.REG[RAX], MASK - 1)
        self.assertEqual(sim.trace[-1]["REG"]["rax"], -2)
        self.assertEqual(sim.PC, 10)

    def test_arithmetic_boundaries(self):
        # ifun, rA, rB, expected unsigned result, ZF, SF, OF
        cases = [
            (0, 1, SIGN - 1, SIGN, 0, 1, 1),
            (0, MASK, SIGN, SIGN - 1, 0, 0, 1),
            (0, 1, MASK, 0, 1, 0, 0),
            (0, SIGN, SIGN, 0, 1, 0, 1),
            (1, 1, SIGN, SIGN - 1, 0, 0, 1),
            (1, MASK, SIGN - 1, SIGN, 0, 1, 1),
            (1, 9, 4, MASK - 4, 0, 1, 0),
            (1, 9, 9, 0, 1, 0, 0),
            (1, SIGN, SIGN, 0, 1, 0, 0),
            (2, SIGN | 3, SIGN | 5, SIGN | 1, 0, 1, 0),
            (2, 0, MASK, 0, 1, 0, 0),
            (3, MASK, SIGN - 1, SIGN, 0, 1, 0),
            (3, MASK, MASK, 0, 1, 0, 0),
        ]
        for fn, a, b, result, zf, sf, of in cases:
            with self.subTest(ifun=fn, a=a, b=b):
                sim = self.make_sim(bytes((0x60 | fn, 0x01, 0)))
                sim.REG[RAX], sim.REG[RCX] = a, b
                sim.CC["OF"] = 1  # 位运算必须清除旧 OF。
                self.run_sim(sim)
                self.assertEqual(sim.REG[RCX], result)
                self.assertEqual(sim.REG[RAX], a)
                self.assertEqual(sim.CC, {"ZF": zf, "SF": sf, "OF": of})

    def test_all_conditions_for_cmov_and_jump(self):
        # 独立真值表：索引为 ZF*4 + SF*2 + OF；列依次为 always/le/l/e/ne/ge/g。
        truth = (
            (1, 0, 0, 0, 1, 1, 1),
            (1, 1, 1, 0, 1, 0, 0),
            (1, 1, 1, 0, 1, 0, 0),
            (1, 0, 0, 0, 1, 1, 1),
            (1, 1, 0, 1, 0, 1, 0),
            (1, 1, 1, 1, 0, 0, 0),
            (1, 1, 1, 1, 0, 0, 0),
            (1, 1, 0, 1, 0, 1, 0),
        )
        for index, row in enumerate(truth):
            cc = {"ZF": index >> 2, "SF": (index >> 1) & 1, "OF": index & 1}
            for fn, taken in enumerate(row):
                for opcode in (0x20, 0x70):
                    with self.subTest(cc=cc, ifun=fn, opcode=opcode):
                        code = bytes((opcode | fn, 0x01, 0)) if opcode == 0x20 else bytes((opcode | fn,)) + quad(32)
                        sim = self.make_sim(code)
                        sim.REG[RAX], sim.REG[RCX] = 42, 99
                        sim.CC = dict(cc)
                        self.run_sim(sim)
                        if opcode == 0x20:
                            self.assertEqual(sim.REG[RCX], 42 if taken else 99)
                            self.assertEqual(sim.PC, 2)
                        else:
                            self.assertEqual(sim.PC, 32 if taken else 9)
                        self.assertEqual(sim.CC, cc)

    def test_memory_roundtrip_negative_displacement_and_unaligned_address(self):
        code = b"\x40\x01" + quad(-3) + b"\x50\x21" + quad(-3) + b"\x00"
        sim = self.make_sim(code)
        sim.REG[RAX], sim.REG[RCX] = MASK, 128
        self.run_sim(sim)
        self.assertEqual(sim.memory[125:133], b"\xff" * 8)
        self.assertEqual(sim.REG[2], MASK)
        self.assertEqual(sim.PC, 20)

    def test_address_addition_wraps_to_64_bits(self):
        sim = self.make_sim(b"\x50\x01" + quad(129) + b"\x00")
        sim.REG[RCX] = MASK
        sim.memory[128:136] = quad(1234)
        self.run_sim(sim)
        self.assertEqual(sim.REG[RAX], 1234)

    def test_last_complete_quadword_is_accessible(self):
        sim = self.make_sim(b"\x40\x01" + quad(0) + b"\x50\x21" + quad(0) + b"\x00")
        sim.REG[RAX], sim.REG[RCX] = 0x0123456789ABCDEF, 248
        self.run_sim(sim)
        self.assertEqual(sim.STAT, HLT)
        self.assertEqual(sim.memory[248:256], bytes.fromhex("efcdab8967452301"))
        self.assertEqual(sim.REG[2], 0x0123456789ABCDEF)

    def test_push_rsp_stores_old_value(self):
        sim = self.make_sim(b"\xa0\x4f\xb0\x0f\x00")
        sim.REG[RSP] = 128
        self.run_sim(sim)
        self.assertEqual(sim.REG[RAX], 128)
        self.assertEqual(sim.REG[RSP], 128)
        self.assertEqual(sim.memory[120:128], quad(128))

    def test_pop_rsp_memory_value_wins_over_increment(self):
        sim = self.make_sim(b"\xb0\x4f\x00")
        sim.REG[RSP] = 128
        sim.memory[128:136] = quad(200)
        self.run_sim(sim)
        self.assertEqual(sim.REG[RSP], 200)

    def test_call_and_ret_save_next_instruction_address(self):
        sim = self.make_sim(b"\x80" + quad(32) + b"\x00")
        sim.REG[RSP] = 128
        sim.memory[32] = 0x90
        self.run_sim(sim)
        self.assertEqual([s["PC"] for s in sim.trace], [32, 9, 9])
        self.assertEqual([s["REG"]["rsp"] for s in sim.trace], [120, 128, 128])
        self.assertEqual(sim.memory[120:128], quad(9))

    def test_invalid_opcodes(self):
        for byte in (0xC0, 0xD0, 0xE0, 0xFF):
            with self.subTest(byte=byte):
                sim = self.run_sim(self.make_sim(bytes((byte,))))
                self.assertEqual((sim.STAT, sim.PC), (INS, 0))

    def test_invalid_function_codes(self):
        allowed = {2: range(7), 6: range(4), 7: range(7)}
        for opcode in range(12):
            for fn in range(16):
                if fn in allowed.get(opcode, (0,)):
                    continue
                with self.subTest(opcode=opcode, ifun=fn):
                    sim = self.run_sim(self.make_sim(bytes(((opcode << 4) | fn,))))
                    self.assertEqual((sim.STAT, sim.PC), (INS, 0))

    def test_invalid_register_fields(self):
        encodings = [(0x20, 0xF0), (0x20, 0x0F), (0x30, 0x00), (0x30, 0xFF),
                     (0x40, 0xF0), (0x40, 0x0F), (0x50, 0xF0), (0x50, 0x0F),
                     (0x60, 0xF0), (0x60, 0x0F), (0xA0, 0x00), (0xA0, 0xFF),
                     (0xB0, 0x00), (0xB0, 0xFF)]
        for opcode, registers in encodings:
            with self.subTest(opcode=opcode, registers=registers):
                sim = self.run_sim(self.make_sim(bytes((opcode, registers)) + bytes(8)))
                self.assertEqual((sim.STAT, sim.PC), (INS, 0))

    def test_pc_out_of_range(self):
        for pc in (-1, 256, MASK):
            with self.subTest(pc=pc):
                sim = self.make_sim(b"")
                sim.PC = pc
                self.run_sim(sim)
                self.assertEqual((sim.STAT, sim.PC), (ADR, pc))

    def test_truncated_register_byte(self):
        sim = self.run_sim(self.make_sim(b"\x20", pc=255))
        self.assertEqual((sim.STAT, sim.PC), (ADR, 255))

    def test_truncated_immediate(self):
        for code, pc in ((b"\x30\xf0" + bytes(7), 247), (b"\x70" + bytes(7), 248)):
            with self.subTest(pc=pc):
                sim = self.make_sim(code, pc=pc)
                sim.REG[RAX] = 77
                self.run_sim(sim)
                self.assertEqual((sim.STAT, sim.PC, sim.REG[RAX]), (ADR, pc, 77))

    def test_failed_store_does_not_partially_write_or_advance_pc(self):
        for addr in (249, MASK):
            with self.subTest(addr=addr):
                sim = self.make_sim(b"\x40\x01" + quad(0))
                sim.REG[RAX], sim.REG[RCX] = MASK, addr
                before = bytes(sim.memory)
                self.run_sim(sim)
                self.assertEqual((sim.STAT, sim.PC), (ADR, 0))
                self.assertEqual(bytes(sim.memory), before)

    def test_failed_push_retains_course_writeback_semantics(self):
        # 原始框架在 memory_stage 后无条件 write_back；prog10 标准答案要求 rsp=-8。
        sim = self.make_sim(b"\xa0\x0f" + irmov(RAX, 99))
        sim.REG[RAX] = 7
        before = bytes(sim.memory)
        self.run_sim(sim)
        self.assertEqual((sim.STAT, sim.PC, sim.REG[RSP]), (ADR, 0, MASK - 7))
        self.assertEqual(sim.REG[RAX], 7)
        self.assertEqual(bytes(sim.memory), before)
        self.assertEqual(len(sim.trace), 1)

    def test_failed_load_retains_course_writeback_semantics(self):
        sim = self.make_sim(b"\x50\x01" + quad(0))
        sim.REG[RCX], sim.REG[RAX] = 249, 77
        self.run_sim(sim)
        self.assertEqual((sim.STAT, sim.PC), (ADR, 0))
        self.assertEqual(sim.REG[RAX], 0)  # read_mem 失败返回 0，仍执行框架规定的写回。

    def test_failed_pop_does_not_execute_following_instruction(self):
        sim = self.make_sim(b"\xb0\x0f" + irmov(RCX, 99))
        sim.REG[RSP], sim.REG[RAX] = 249, 77
        self.run_sim(sim)
        self.assertEqual((sim.STAT, sim.PC), (ADR, 0))
        self.assertEqual((sim.REG[RSP], sim.REG[RAX], sim.REG[RCX]), (257, 0, 0))

    def test_jump_to_bad_address_fails_on_next_fetch(self):
        sim = self.run_sim(self.make_sim(b"\x70" + quad(256)))
        self.assertEqual([s["STAT"] for s in sim.trace], [AOK, ADR])
        self.assertEqual([s["PC"] for s in sim.trace], [256, 256])

    def test_yo_parser_comments_blank_lines_and_data(self):
        sim = Y86Simulator(mem_size=256)
        sim.load_program(io.StringIO("\n | comment\n0x000: 30f0feffffffffffffff | irmovq $-2,%rax\n0x00a: 00 | halt\n0x080: 0102030405060708 | data\n"))
        self.run_sim(sim)
        self.assertEqual(sim.trace[-1]["REG"]["rax"], -2)
        self.assertEqual(sim.memory[128:136], bytes(range(1, 9)))


if __name__ == "__main__":
    unittest.main()
