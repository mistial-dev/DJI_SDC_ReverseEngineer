"""Unwrap DJI Power-series firmware modules into raw binaries.

usage: fw_unpack.py <firmware_dir> <out_dir>

Layers handled:
  IM*H v2 container : 0xE0 header + 0x100 signature, then payload (size at 0x18). Payload stored in the clear here.
  A5 5A 55 AA header: name @0x0A, version @0x1B (4 bytes, reversed), u32 @0x1F (low bits = header size),
                      u32 load address @0x23, u32 payload size @0x27, 16-byte MD5 of payload @0x2B.
Writes <out_dir>/<name>.bin plus index.json / index.md describing each image.
"""
import sys, os, glob, json, math, hashlib, struct, collections, re


def entropy(b):
    if not b:
        return 0.0
    c = collections.Counter(b)
    n = len(b)
    return -sum(v / n * math.log2(v / n) for v in c.values())


def cortex_m(payload, load):
    """Return (sp, reset) if payload starts with a plausible Cortex-M vector table."""
    if len(payload) < 8:
        return None
    sp, rst = struct.unpack_from("<II", payload, 0)
    if 0x1FF00000 <= sp < 0x20100000 and rst & 1:  # HC32F4 SRAMH starts at 0x1FFE0000
        return sp, rst
    return None


def guess_base(payload):
    """For images without a load address: choose the 0x1000-aligned base under which the most
    in-image pointers land exactly on the start of a NUL-preceded ASCII string."""
    starts = set(m.start() for m in re.finditer(rb"(?<=\x00)[\x20-\x7e]{6,}\x00", payload))
    words = struct.unpack_from("<%dI" % (len(payload) // 4), payload, 0)
    rst = words[1] & ~1
    best = (-1, None)
    lo = (rst - len(payload)) & ~0xFFF
    for base in range(max(lo, 0), (rst & ~0xFFF) + 0x1000, 0x1000):
        score = sum(1 for w in words if base <= w < base + len(payload) and (w - base) in starts)
        if score > best[0]:
            best = (score, base)
    return best[1]


def unpack(path):
    d = open(path, "rb").read()
    info = {"file": os.path.basename(path), "size": len(d), "md5": hashlib.md5(d).hexdigest(), "layers": []}
    body = d
    if body[:4] == b"IM*H":
        hdr, sig, psize, total = struct.unpack_from("<I", body, 0x10)[0], struct.unpack_from("<I", body, 0x14)[0], \
            struct.unpack_from("<I", body, 0x18)[0], struct.unpack_from("<I", body, 0x08)[0]
        info["layers"].append("IM*H")
        info["imah"] = {"auth_key": body[0x28:0x2C].decode("ascii", "replace"),
                        "enc_key": body[0x2C:0x30].strip(b"\0").decode("ascii", "replace"),
                        "module": body[0x40:0x44].decode("ascii", "replace"),
                        "target": body[0x60:0x68].split(b"\0")[0].decode("ascii", "replace")}
        body = body[hdr + sig: hdr + sig + psize]
    load = None
    if body[:4] == bytes.fromhex("a55a55aa"):
        info["layers"].append("A55A")
        name = body[0x0A:0x1B].split(b"\0")[0].decode("ascii", "replace")
        v = body[0x1B:0x1F]
        f1, load, size = struct.unpack_from("<III", body, 0x1F)
        md5 = body[0x2B:0x3B].hex()
        hsize = f1 & 0xFFFF  # header length; the IM*H layer may add trailing padding, so do not derive it from the total
        payload = body[hsize:hsize + size]
        info["inner"] = {"name": name, "version": "%02x.%02x.%02x.%02x" % (v[3], v[2], v[1], v[0]),
                         "field_0x1f": "0x%08x" % f1, "header_size": hsize,
                         "md5_ok": hashlib.md5(payload).hexdigest() == md5}
        body = payload
    info["payload_size"] = len(body)
    info["entropy"] = round(entropy(body), 2)
    info["encrypted"] = info["entropy"] > 7.9
    cm = cortex_m(body, load)
    if load is None and cm:
        load = guess_base(body)
        info["load_guessed"] = True
    info["load_address"] = None if load is None else "0x%08x" % load
    if cm and not info["encrypted"]:
        info["arch"] = "ARM Cortex-M (Thumb, little-endian)"
        info["initial_sp"] = "0x%08x" % cm[0]
        info["reset_vector"] = "0x%08x" % cm[1]
        info["reset_in_image"] = load is not None and load <= (cm[1] & ~1) < load + len(body)
    elif info["encrypted"]:
        info["arch"] = "unknown (payload encrypted)"
    else:
        info["arch"] = "unknown (no Cortex-M vector table at offset 0)"
    strs = re.findall(rb"[\x20-\x7e]{6,}", body)
    info["sdc_strings"] = sum(1 for s in strs if re.search(rb"sdc", s, re.I))
    return info, body


def main():
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    seen, index = {}, []
    for path in sorted(glob.glob(os.path.join(src, "**", "*.fw.sig"), recursive=True)):
        b = os.path.basename(path)
        if b in seen:
            continue
        seen[b] = 1
        info, body = unpack(path)
        info["bin"] = b.replace(".pro.fw.sig", ".bin")
        open(os.path.join(out, info["bin"]), "wb").write(body)
        index.append(info)
    json.dump(index, open(os.path.join(out, "index.json"), "w"), indent=1)
    with open(os.path.join(out, "index.md"), "w", encoding="utf-8") as f:
        f.write("| bin | inner name | size | load addr | arch | reset | entropy | md5 ok | sdc strings |\n|---|---|---|---|---|---|---|---|---|\n")
        for i in index:
            inner = i.get("inner", {})
            f.write("| %s | %s | %d | %s%s | %s | %s | %.2f | %s | %d |\n" % (
                i["bin"], inner.get("name", i.get("imah", {}).get("target", "")), i["payload_size"],
                i["load_address"], " (guessed)" if i.get("load_guessed") else "", i["arch"],
                i.get("reset_vector", ""), i["entropy"], inner.get("md5_ok", ""), i["sdc_strings"]))
    for i in index:
        print("%-44s %-16s %7d load=%-11s ent=%.2f %-5s rst=%-10s inimg=%-5s sdc=%d" % (
            i["bin"], i.get("inner", {}).get("name", i.get("imah", {}).get("target", "")), i["payload_size"],
            i["load_address"], i["entropy"], i.get("inner", {}).get("md5_ok", "-"),
            i.get("reset_vector", "-"), i.get("reset_in_image", "-"), i["sdc_strings"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
