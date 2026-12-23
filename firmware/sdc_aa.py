"""Frames of the "requested-voltage" protocol the Power 1000 speaks on an SDC port whose ID pin reads 0 mV.

Read from main board 16.10.00.72 (handler 0x0801c148). NOT tested on hardware.

    AA | b1 | b2 | cmd | len | payload[len] | crc

crc = CRC-8, reflected polynomial 0x8C, start value 0, over b1..payload. Serial, 9600 baud.
The attached device sends requests; the station answers with b1 = 1, b2 = 0 and the same cmd.
The station does not check b1 or b2 of a request.

Run `python sdc_aa.py` for a self-test, or `python sdc_aa.py set 15.0 8.0` to print a request.
"""
import struct, sys

CMD_INFO, CMD_SERIAL, CMD_OUTPUT, CMD_STATUS, CMD_INFO2, CMD_SET = 1, 2, 3, 4, 5, 6
MAX_CURRENT_A = 12.0  # the station cuts anything higher to 12.0 A


def crc8(data, crc=0):
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc


def encode(cmd, payload=b"", b1=0, b2=1):
    body = bytes([b1, b2, cmd, len(payload)]) + bytes(payload)
    return b"\xaa" + body + bytes([crc8(body)])


def decode(frame):
    """Return (b1, b2, cmd, payload) or raise ValueError."""
    if len(frame) < 6 or frame[0] != 0xAA:
        raise ValueError("not an AA frame")
    n = frame[4]
    if len(frame) < 6 + n:
        raise ValueError("short frame")
    if crc8(frame[1:5 + n]) != frame[5 + n]:
        raise ValueError("bad crc")
    return frame[1], frame[2], frame[3], bytes(frame[5:5 + n])


def frames(buf):
    """Yield every valid frame found in a byte stream."""
    i = 0
    while i + 6 <= len(buf):
        if buf[i] == 0xAA and i + 6 + buf[i + 4] <= len(buf):
            try:
                yield decode(buf[i:i + 6 + buf[i + 4]])
                i += 6 + buf[i + 4]
                continue
            except ValueError:
                pass
        i += 1


def set_output(volts, amps):
    """cmd 6: ask the station for this voltage and current (units of 0.1 V and 0.1 A)."""
    return encode(CMD_SET, struct.pack("<HH", round(volts * 10), round(amps * 10)))


def output_on(on=True):
    return encode(CMD_OUTPUT, bytes([1 if on else 0]))


def parse_status(payload):
    """cmd 4 reply: only the first two fields are understood."""
    v, i = struct.unpack_from("<HH", payload)
    return {"volts": v / 10, "amps": i / 10, "raw": payload.hex()}


def _selftest():
    assert crc8(b"123456789") == 0xA1          # CRC-8/MAXIM check value
    f = set_output(15.0, 8.0)
    assert f == bytes.fromhex("aa0001060496005000") + bytes([crc8(bytes.fromhex("0001060496005000"))])
    assert decode(f) == (0, 1, CMD_SET, bytes.fromhex("96005000"))
    assert list(frames(b"\x00\xaa" + f + output_on())) == [decode(f), decode(output_on())]
    try:
        decode(f[:-1] + bytes([f[-1] ^ 1]))
        raise AssertionError
    except ValueError:
        pass
    assert parse_status(bytes.fromhex("96005000") + bytes(19))["volts"] == 15.0
    print("ok")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "set":
        print(set_output(float(sys.argv[2]), float(sys.argv[3])).hex(" "))
    else:
        _selftest()
