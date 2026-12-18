Follow-up to my comment above: a correction, the same analysis repeated on the newer stations and the chargers, and what could not be read. Same caveat as before: static analysis only, nothing tested on hardware.

**AI disclosure:** as before, this was done with Claude (Anthropic's AI assistant), which did the firmware analysis and drafted this text.

## Correction: which station is which

DJI Assistant 2 carries a name table for the product codes. I had `dy201` down as the Power 1000; the tool calls it the Power 500. I edited the comment above accordingly.

| Code | Name in DJI Assistant 2 | Firmware on the Assistant 2 server |
|---|---|---|
| `dy201` | DJI Power 500 | yes, main board readable |
| `dy301` / `dy301pro` | DJI Power 1000 | **none** |
| `dy302` | DJI Power 1000 V2 | yes, main board encrypted |
| `dy303` | DJI Power 1000 Mini | yes, main board encrypted |
| `dy401` | DJI Power 2000 | yes, main board encrypted |
| `dy411` | DJI Power Auro 2000 Elite | yes, main board encrypted |
| `dy211` | Power 300 | none |

So the ID table, the battery model list and the charging loop in my first comment come from the Power 500 image. Its release note for v01.00.0500 ("support to charge the DJI Air 3S battery via the SDC Lite port") lines up with `WA234` appearing in that version.

## Power 2000 and the other newer stations

The main-board and BMS images of `dy302`, `dy303`, `dy401` and `dy411` are properly encrypted (entropy 8.0, no repeated 16-byte blocks), and the key is not in anything downloadable. The Power 2000 and 1000 V2 have no separate SDC processor image, so on those the ID table and the battery handling sit in the encrypted main board and I can't say whether they match the Power 500. I found no copy of the ID-voltage table in any other image.

What is readable on those products: the inverter boards, the SDC processor of the 1000 Mini and the Auro, and all four chargers.

- **1000 Mini `sdc_mcu`, Auro `inverter_sdc`:** these sit between the main board and the port. The main board drives them with `0x5a/51`, `54`, `72`–`75`, `98`, `c2`. The Auro image has reply handlers for the full UART battery set from my first comment (`0x0d/01`, `02`, `03`, `04`, `c0`, `da` and `23`), so the same battery protocol, including the authentication command, is still in use on the newest generation.
- **Inverter boards:** `0x5a/94`–`99` and `0x0d/c2`, `d2`, `d3`. Internal, not on the SDC pins as far as I can tell.

## Chargers

**`dc400` and `dc100`** (shipped with the 1000 V2 and the 2000) are the same code line as the Power 500's MPPT and car charger, versions 16.11 and 16.13, with an identical command table. Everything in section 3 of my first comment applies to them unchanged.

**`dc1000` (1 kW Super Fast Car Charger) and `dc1800`** use `0x5a/70` and `0x5a/71`, as elecblu's captures show. The charger's own handlers fill in most of the unknowns in that README.

`0x5a/70` request: as in elecblu's table, plus byte 5, which is a battery-voltage class. The charger answers with an error code unless the station battery voltage at offset 1 is 32.00–57.60 V (class 0) or 16.00–30.00 V (class 1), and class 2 or higher is always refused. The MPPT applies the same rule.

`0x5a/70` reply (54 bytes on `dc1000`, 56 on `dc1800`), additions to elecblu's table:

| Offset | Size | Meaning |
|---|---|---|
| 1, 2 | u8 | two flag bits each, one per power stage |
| 3, 7, 11, 13 | u16 | four more internal voltages and currents, 0.01 units |
| 19 | u16 | a second power figure, W |
| 29 | u16 | same scaling as the temperature at 31, so probably a second temperature |
| 37, 38 | u8 | state bytes |
| **39** | **u32** | **fault code** (logged as "fault code :0x%x") |
| 43 | u8 | vehicle system type; 3 means 24 V |
| 46 | u16 | a second power limit next to the rated power at 48, W |
| 53 | u8 | flag set when an input voltage is above a threshold |

`0x5a/71` request (17 bytes; reply is `00` plus an echo):

| Offset | Size | Meaning |
|---|---|---|
| 0 | u8 | bit 0 and bit 1: two separate enables, one per power stage. That is why "charge" shows 1 and "recharge" shows 3 |
| 1 | u8 | two more enable bits of the same kind |
| 3 | u8 | mode 0, 1 or 2 |
| 4 | u16 | power setpoint (elecblu's table), stored as sent |
| 6, 8 | u16 | two power limits in W, each clamped to the charger's own maximum (the one it reports at offset 48 of the status reply) |
| 10 | u16 | voltage threshold, mV |
| 12 | u16 | target voltage on the vehicle side, mV |
| 14 | u8 | if 1, the two voltages above are ignored |
| **15** | **u16** | a third voltage, mV. This is the "50" at offset 16 in the README: `00 32` = 12800 |

The three voltages are accepted only between about 11.0 V and 29.0 V. Outside that the charger falls back to 12.8 / 13.0 / 12.8 V, or 25.6 / 26.0 / 25.6 V on a 24 V vehicle system. So the vehicle-side target is settable over the link, within those bounds.

Also on these chargers: `0x5a/0e` with payload `01` puts the charger into low-power mode, and the `0x00/01` version reply has the same 30-byte layout as the MPPT's.

## Is accessory firmware embedded in the station?

No. I scanned every readable image for copies of the other images and for extra vector tables and found none; the Power 500 main board is 153 KB and its MPPT image alone is 47 KB. The main board's log strings show what happens instead: the station keeps the whole downloaded package (a tar file) in its NAND flash, and when an MPPT or car charger turns up on an SDC port ("at sdc %d, found device DEV_MPPT") it looks for a matching module in that tar and relays it with the `0x00/0c`, `07`, `08`, `09`, `0a`, `0b` sequence from my first comment. So the firmware that travels over the SDC link is exactly the module files in the download package (`2107`, `2104`, `1202`–`1205`), which the tools in my branch already unpack.

## Power 1000

Not obtained. The Assistant 2 server accepts a correctly signed request for `dy301` and answers "can't find the record", with every parameter variation I tried. Assistant 2 does carry a version-list entry for `dy301`, so I may be missing a parameter. DJI Home is a Flutter app behind a packer, so a Java decompiler only sees the loader; its firmware calls go to DJI's home API per device serial number, which needs a signed-in account with the station bound to it. It also names `dy301` among its products. I have not gone down that path.

If anyone has a Power 1000 firmware file, or a capture of DJI Home updating one, that is the missing piece for the station most people here own.

## Code

The [`firmware-tools` branch](https://github.com/mistial-dev/DJI_SDC_ReverseEngineer/tree/firmware-tools/firmware) now also has these notes with the product-code table, and a Ghidra script that follows every command-table entry, which is what made the charger handlers above readable.
