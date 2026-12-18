"""Recover the request-signing salt and server host from your own copy of DJI Assistant 2 (Power Series).

usage: da2_salt.py <path to DJIEngine/DJIServices/DJIChargingCaseService.dll>   (needs: pip install pefile capstone)

The DJIServerApi constructor builds both strings one byte at a time (push imm8 / append call). Each stored
byte is rotated right by (index & 7) and XORed with a 17-byte table in .rdata. This script replays that.
Prints two lines, HOST=... and SALT=..., and writes them to da2_secrets.json next to this script, which
da2_fw.py reads. The salt is deliberately not included in this repository.
"""
import json, os, re, sys
import capstone, pefile

def recover(dll):
    pe = pefile.PE(dll)
    img, base = pe.get_memory_mapped_image(), pe.OPTIONAL_HEADER.ImageBase
    text = [s for s in pe.sections if s.Name.rstrip(b"\0") == b".text"][0]
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    md.skipdata = True
    blobs, cur, last, keys = [], None, None, []
    for ins in md.disasm(img[text.VirtualAddress:text.VirtualAddress + text.Misc_VirtualSize], base + text.VirtualAddress):
        op = ins.op_str
        if ins.mnemonic == "push":
            try:
                v = int(op, 0)
                last = v & 0xff if -128 <= v <= 255 else None
            except ValueError:
                pass  # push of a register: keep the last immediate
        elif ins.mnemonic == "call":
            if op == "dword ptr [eax + 0x20]":
                cur = []
                blobs.append((cur, keys[-1] if keys else None))
            elif re.fullmatch(r"dword ptr \[e[ad]x \+ 0xc\]", op) and cur is not None and last is not None:
                cur.append(last)
            elif op == "dword ptr [eax + 0x18]":
                cur = None
        elif ins.mnemonic == "mov":
            k = re.fullmatch(r"bl, byte ptr \[eax \+ (0x[0-9a-f]{6,8})\]", op)
            if k:
                keys.append(int(k.group(1), 16))
    out = {}
    key_va = keys[0]
    key = img[key_va - base:key_va - base + 17]
    strs = []
    for b, _ in blobs:
        s = bytes((((x >> (i & 7)) | (x << (8 - (i & 7)))) & 0xff) ^ key[i % 17] for i, x in enumerate(b))
        strs.append(s.rstrip(b"\0"))
    # the constructor decodes the salt and then the firmware host, one after the other
    for s, nxt in zip(strs, strs[1:]):
        if re.fullmatch(rb"[0-9A-Za-z]{32}", s) and re.fullmatch(rb"https://[\x21-\x7e]+", nxt):
            out = {"SALT": s.decode(), "HOST": nxt.decode()}
            break
    return out

if __name__ == "__main__":
    r = recover(sys.argv[1])
    for k in ("HOST", "SALT"):
        print(f"{k}={r.get(k, 'NOT FOUND')}")
    if len(r) == 2:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "da2_secrets.json"), "w") as f:
            json.dump(r, f)
