"""Read the WM630 battery-authentication key out of your own copy of a station main-board image.

usage: battery_key.py <raw main-board image> [load address hex, default 08010000]   (needs: pip install unicorn)

Works on the Power 500 (dy201) and Power 1000 (dy301) main board (module 1105). The key is not in this
repository. It sits in the image's compressed initialised data, so the script unpacks that with
initdata.py and then follows the pointer the authentication code uses: the routine that logs
"[SDC_BAT_AUTH] Encrypt aes ..." keeps the key's RAM address in the literal pool just before that text.

What the key does: a serial battery that reports the name WM630 hands the station a 32-byte challenge
(DUML 0x0d/0x23, sub-command "00"). The station encrypts it with this key, 16 bytes at a time, and sends
it back (sub-command "10"). The routine is plain AES-128-ECB encryption: running the station's own code
in an emulator on a known input gives the same bytes as a standard AES library. Not tested against a
real battery.
"""
import struct, sys
from initdata import unpack

MARK = b"[SDC_BAT_AUTH] Encrypt aes"


def find_key(path, base=0x08010000):
    img = open(path, "rb").read()
    regions = unpack(path, base)
    at = img.find(MARK)
    if at < 0 or not regions:
        return None
    for back in range(1, 24):                       # literal pool words just before the log text
        if at - back < 0:
            break
        ptr = struct.unpack_from("<I", img, at - back)[0]
        for (_, dst, size, _), ram in regions.items():
            if dst <= ptr <= dst + size - 16:
                key = ram[ptr - dst:ptr - dst + 16]
                if len(set(key)) >= 12:             # a key, not a zeroed buffer or a pointer table
                    return ptr, key
    return None


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    r = find_key(sys.argv[1], int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x08010000)
    if not r:
        sys.exit("key not found (is this a dy201 or dy301 module 1105 image?)")
    print("RAM address 0x%08x" % r[0])
    print("KEY (hex)   " + r[1].hex())
