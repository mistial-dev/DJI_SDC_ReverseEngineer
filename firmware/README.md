# Getting and reading DJI Power firmware

For what the firmware says about the protocol, and what is still open, start with [PROTOCOL.md](PROTOCOL.md).

Scripts to download the DJI Power station and accessory firmware from DJI's update server, unpack it, and
find the SDC protocol code in it. No DJI account and no device are needed.

Unofficial, not affiliated with DJI. The firmware is DJI's; it is not redistributed here, and neither is
the request-signing salt. You recover the salt from your own copy of DJI Assistant 2.

## Steps

```
pip install pefile capstone
```

1. Download **DJI Assistant 2 (Power Series)** from DJI's download page and unpack or install it.
2. Recover the server host and signing salt (writes `da2_secrets.json`, which is git-ignored):

   ```
   python da2_salt.py "<...>/DJIEngine/DJIServices/DJIChargingCaseService.dll"
   ```

3. Download every version of every module, MD5-checked against the manifest:

   ```
   python da2_pull.py firmware_out dy201 dy302 dy303 dy401 dy411
   ```

4. Strip the containers and get raw images plus an index with CPU and load address:

   ```
   python fw_unpack.py firmware_out extracted
   ```

5. List the DUML command tables of an image (command set, id, request and reply handler):

   ```
   python cmdtab.py extracted/dy201_1105_v16.02.01.53_20241029.bin 0x08010000
   ```

6. Optional, with Ghidra: import an image as `ARM:LE:32:Cortex` raw binary at its load address and run
   `ghidra_scripts/DecompileAll.java <out_dir>`. It first turns every table-referenced handler into a
   function (auto-analysis misses them), then writes one `.c` file with each function's callers and the
   strings it uses. `fn.py <file.c> <address> ...` prints single functions from that file.

## How the server is queried

All requests are GETs with an MD5 signature, empty `token` and `account`:

| Path | Parameters | `signature` = MD5 of |
|---|---|---|
| `/getfile/getallfile` | `product_id, token, signature, account, eng, country` | `salt + product_id + token` |
| `/getfile/download` | `product_version, product_id, token, device, signature, account, sub_product_type, eng` | `salt + product_id + product_version + token` |
| `/getfile/firmware` | `module_version, product_version, module_id, token, product_id, filename, signature, account` | `salt + product_id + product_version + module_id + module_version + token` |

The first returns the version list, the second the module manifest (XML, inside a signed `IM*H`
container on newer products), the third one module file.

Product ids with firmware on the server (December 2026): `dy201`, `dy302`, `dy303`, `dy401`, `dy411`.
No record for `dy211`, `dy301`, `ps3030`.

The original Power 1000 (`dy301`) is served from a different, unsigned path. `power1000_fetch.py <out_dir>`
downloads and unpacks every version; see `NOTES-power1000.md`.

## File format

Each `.pro.fw.sig` is an `IM*H` container: 0xE0 header, 0x100 signature, payload size at 0x18, target
tag at 0x60. Inside is an `A5 5A 55 AA` header with module name (0x0A), version (0x1B), header size
(low 16 bits of the u32 at 0x1F), load address (0x23), size (0x27) and MD5 (0x2B).

All plaintext images are Cortex-M Thumb, little-endian:

| Images | Load address |
|---|---|
| `dy201` main board (`1105`) | `0x08010000` |
| `dy201` MPPT, car charger, DC/DC, AC/DC; `dc400`, `dc100` | `0x10007200` |
| HC32F4 boards: `sdc_mcu`, inverters, `dc1800`, `dc1000` | `0x0001A000` |
| `dy411` PoE module | `0x08040000` (inferred from string pointers) |

Encrypted and not readable: every BMS image, and the main board of `dy302`, `dy303`, `dy401`, `dy411`.

## Finding the protocol code by hand

Search for the DUML CRC8 table (reflected poly `0x8C`) and CRC16 table (reflected poly `0x8408`). The
dispatch tables are arrays of 12-byte entries `{u8 cmd_set, u8 cmd_id, u16 0, request handler, reply
handler}`, which is what `cmdtab.py` scans for.
