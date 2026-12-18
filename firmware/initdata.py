"""Unpack the initialised RAM data of a Keil-built image by emulating its own startup decompressor.
usage: initdata.py <raw image> <load addr hex> [ram addr hex to compare-with-file ...]
Prints the region table; returns RAM bytes via unpack()."""
import struct, sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import *

def unpack(path, base):
    d = open(path, "rb").read(); end = base + len(d); out = {}
    for o in range(0, min(len(d) - 15, 0x400), 4):
        src, dst, size, fn = struct.unpack_from("<4I", d, o)
        if base <= src < end and 0x20000000 <= dst < 0x20100000 and 0 < size < 0x40000 and base <= (fn & ~1) < end:
            mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            mu.mem_map(base & ~0xfff, (len(d) + 0x1fff) & ~0xfff); mu.mem_write(base, d)
            mu.mem_map(0x20000000, 0x100000); mu.mem_map(0x10000000, 0x1000)
            mu.reg_write(UC_ARM_REG_R0, src); mu.reg_write(UC_ARM_REG_R1, dst); mu.reg_write(UC_ARM_REG_R2, size)
            mu.reg_write(UC_ARM_REG_SP, 0x200ff000); mu.reg_write(UC_ARM_REG_LR, 0x10000001)
            try:
                mu.emu_start(fn | 1, 0x10000000, count=5_000_000)
            except Exception as e:
                continue
            if mu.reg_read(UC_ARM_REG_PC) & ~1 != 0x10000000: continue
            out[(src, dst, size, fn)] = bytes(mu.mem_read(dst, size))
    return out

if __name__ == "__main__":
    for k, v in unpack(sys.argv[1], int(sys.argv[2], 16)).items():
        print("src %08x dst %08x size %x fn %08x nonzero %d" % (*k, sum(1 for b in v if b)))
