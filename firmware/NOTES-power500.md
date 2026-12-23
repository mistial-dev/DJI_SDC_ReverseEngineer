# DJI Power 500 (dy201): SDC device table, drone batteries, charger input

Read from firmware only; nothing here has been run against hardware. Source: main board (module `1105`)
v16.02.01.53 (2024-10-29), cross-checked against the solar charger (`2107`) and car charger (`2104`)
images, which hold the other end of the same commands.

This is the text of the first analysis comment on pull request 1, kept here so it lives with the code.
For the Power 1000 see `NOTES-power1000.md`; for an overview of everything see `PROTOCOL.md`.

## 1. Device types: the ID pin is an 8-entry table

The station reads the ID pin as a voltage and compares it against `{300, 600, 1500, 1800, 2100, 2400, 2700, 3000}` mV, ±50 mV. Above 3200 mV means nothing is plugged in. With the 10 kΩ pull-up to 3.3 V that gives:

| Type | ID voltage | Resistor | Data lines | Peer address | What the firmware does |
|---|---|---|---|---|---|
| 1 | 0.30 V | 1.0 kΩ | UART | `0xeb` | charger input ("DEV_MPPT"), `0x5a/01..03` |
| 2 | 0.60 V | 2.2 kΩ | SMBus | slave `0x0b` | drone battery, woken with 12 V |
| 3 | 1.50 V | **8.2 kΩ** | UART | `0x0b` | drone battery over DUML set `0x0d`, woken with 24 V |
| 4 | 1.80 V | 12 kΩ | none | – | 12 V output |
| 5 | 2.10 V | 18 kΩ | none | – | 24 V output |
| 6 | 2.40 V | **27 kΩ** | none | – | recognised, no handler in this firmware |
| 7 | 2.70 V | 45 kΩ | UART | `0x4b` | address assigned, no handler in this firmware (this station has no expansion battery) |
| 8 | 3.00 V | **100 kΩ** | UART | `0x8b` | handled exactly like type 1 ("DEV_CAR_CHGIN") |

New against both READMEs: 8.2 kΩ, 27 kΩ and 100 kΩ. Two things worth measuring:

- **M2:** this firmware expects the `0x8b` car outlet adapter on **100 kΩ**, not 1 kΩ. 1 kΩ selects peer `0xeb`.
- The 12 V output is not switched on in one step: the setpoint goes 8.0 V, then 9.0 V after 1 s, 11.5 V after a further 3 s and 13.6 V after a further 5 s. That matches the 13.6 V you measured. 24 V is a plain 24.0 V setpoint.

In this station the SDC output stage for types 2–5 is a Southchip SC8815A buck-boost. The firmware's setter accepts **3.0–36.0 V** and logs an error outside that.

## 2. Drone batteries: the battery chooses the voltage

This is the part I think is most useful for building compatible devices. For types 2 and 3 the station does not have a fixed output per battery model. Each cycle it reads a **requested charge voltage and current from the battery** and regulates to that. The debug line is:

```
SDC[%d] req_vol: %d, req_cur: %d; pack_vol: %d, bat_vol: %d, bat_cur: %d; set_vol: %d, set_cur: %d; out_vol: %d (%d), out_cur: %d soc: %d, Temp: %d, FC: %d(%d)
```

Control loop as decompiled:

- Start at `bat_vol + 200 mV`, wait for more than 1 A to flow, then step up 60 mV per second until `req_vol` is reached. Afterwards trim +30 / −20 mV per second against the pack voltage.
- Floor of 9.0 V. I found no clamp against a per-model maximum in this path, only the 3–36 V limit of the converter setter. Needs checking on hardware.
- Current limit = `min(req_cur, model limit)`. Above 45 °C `WA233` and `WA234` drop to 4.2 A; below 15 °C the cold limit applies.
- Charging stops when the battery reports full, or at SOC ≥ 99 % with less than 1 A.

The battery has to identify as a model the station knows. The name is compared as a string:

| Name | Bus | Voltage in table | Current limit (normal / cold) | Notes |
|---|---|---|---|---|
| `WA233` | SMBus | 17.0 V | 7.3 A / 4.0 A | |
| `WA234` | SMBus | 17.2 V | 7.6 A / 2.9 A | added in v16.02.01.53 |
| `WM260` | SMBus | 17.6 V | 8.5 A / 4.0 A | |
| `WA345` / `wa345` | SMBus | 17.0 V | 12.0 A / 6.0 A | added in v16.02.01.53 |
| `PM320` | UART | 26.1 V | 9.0 A / 5.0 A | Matrice 30 (TB30), **no authentication** |
| `WM630` | UART | 26.4 V | 7.7 A / 4.0 A | AES authentication, see below |

Any other name: the port stays off.

### SMBus batteries (type 2, 2.2 kΩ)

Slave address `0x0b`, with PEC. Mostly standard Smart Battery commands plus DJI ones:

| Cmd | Len | Use |
|---|---|---|
| `0x21` | 9 | DeviceName, the model string above |
| `0x08` / `0x09` / `0x0a` | 2 | temperature (0.1 K) / voltage (mV) / current (mA) |
| `0x0d` / `0x0f` / `0x10` | 2 | SOC / remaining / full capacity |
| `0x16` / `0x17` | 2 | BatteryStatus / CycleCount |
| `0x3c`–`0x3f` | 2 | cell voltages 1–4 |
| **`0xea`** | 2 | **requested charge voltage, mV** |
| **`0xe8`** | 2 | **requested charge current, mA** |
| `0xd4` (write) | 2 | sent once after detection and again 1.5 s later |
| `0x55`, `0x35`, `0xdd`, `0xd5`, `0x44`, `0xd8`, `0xb0`/`0xb1`, `0xc1` | – | status words, 16-byte serial, 32-byte block |

Note it uses `0xea` / `0xe8`, not the standard `ChargingVoltage()` `0x15` / `ChargingCurrent()` `0x14`.

### UART batteries (type 3, 8.2 kΩ)

Plain DUML v1, station `0xab` → battery `0x0b`, command set `0x0d`, 100 ms reply timeout. It starts with `0x00/0x01` to `0x0b`, then polls all of these in a row; if any one fails the cycle fails, and five failed cycles drop the port:

| Cmd | Request | Reply (max) | Content |
|---|---|---|---|
| `0x0d/01` static | 4 B | 41 B | model name at reply offset 26 (5 chars) |
| `0x0d/02` dynamic | 9 B | 37 B | voltage mV @2, current mA (s16) @6, temperature 0.1 °C @18, SOC @21, status bits @26–27 |
| `0x0d/04` barcode | 9 B | 19 B | 16-byte serial @3 |
| `0x0d/c0` charge info | 9 B | 16 B | **requested voltage mV @2, requested current mA @4**, mode @14, flags @15 (bit 1 = full, bit 2 = charger authenticated) |
| `0x0d/da` internal | 1 B | 34 B | pack voltage @8 |
| `0x0d/03` cells | 4 B | 34 B | cell count @2, cell voltages from @3 |

Offsets count from the first reply payload byte, which I take to be the return code. In the `0x0d/c0` request, byte 1 is 1 while the station's output is on.

### `0x0d/0x23` authentication

elecblu's README asks whether `0x23` is used. It is, for `WM630` only, and the direction is the interesting part: **the battery authenticates the charger**. The station sends `0x0d/23` (35 bytes, sub-command `30 30`), gets a 32-byte challenge back, AES-encrypts it with a key stored in the main-board firmware, and returns it with sub-command `31 30`. It repeats until bit 2 of the `0xc0` flags is set, and gives up after 10 rounds ("WM630 battery authenticated charger failed"). For `PM320` this step is skipped entirely.

## 3. Charger input (types 1 and 8): `0x5a/01..03`

Having both ends of the link removes most of the guessing in the existing tables.

**`0x5a/01` static info**, request `01`, reply 25 bytes: return code, firmware version as 4 bytes (`16 00 0b 10` = v16.11.00.22), one variant byte, three constant bytes that look like a date (`15 09 17` = 21-09-23), then a 16-byte serial.

**`0x5a/02` dynamic info**, reply 29 bytes. Offsets match what both READMEs already have. Additions and firmware names:

| Offset | Size | Firmware name / source |
|---|---|---|
| 1 | u32 | status word |
| 5, 7 | u16 | `chg` voltage, current (0.01 V / 0.01 A) |
| 9, 11 | u16 | input voltage, current |
| 13 | u8 | number of active PV inputs |
| 14 | u8 | `rd` (ready) |
| 15 | u16 | power, W |
| 17 | u16 | temperature, 0.1 °C |
| 19, 21, 23 | u16 | `pv` 1–3 voltage |
| **25** | u16 | a fourth voltage, same scaling |
| **27, 28** | u8 | two more flags |

**`0x5a/03` charge control**, request 10 bytes, reply 11 bytes. This settles **M6**:

| Offset | Size | Meaning |
|---|---|---|
| 0 | u8 | 0 = read back only, non-zero = apply |
| 1 | u16 | **charge voltage the station's BMS asks for**, 0.01 V. Station sends 25.00 V if it has no value |
| 3 | u16 | **charge current the BMS asks for**, 0.01 A. Station sends 2.00 A if it has no value |
| 5 | u8 | enable |
| 6 | u8 | second enable, taken from an internal state |
| 7 | u8 | range: 0 or 1 |
| 8 | u16 | station-computed power figure, W |

So yhzyhzyhz's reading is the right one: these are limits handed to the charger. They are the BMS's requested values, which is why they track battery voltage in elecblu's captures. The MPPT **rejects** the request (return code 1) unless the voltage is 32.00–57.60 V with range 0, or 16.00–30.00 V with range 1. The reply is return code, the six values as stored, and one extra status byte at offset 10. The station switches the port between two power paths depending on that byte; I have not worked out which is which.

Five failed polls in a row and the station clears the enable and marks the device lost.

**`0x00/0x01` reply (M3):** the MPPT answers with the standard 30-byte DUML version reply: return code, `01`, 16 bytes of hardware id (all zero in the MPPT), loader version (u32), app version (u32, `16 00 0b 10`), then `01 00 00 00`.

Other commands in the MPPT and car-charger tables: `0x5a/05`, `06` (read/write two 16-byte strings), `07`–`0c`, and `0x00/07`–`0c`. The 1.8 kW and 1 kW chargers (`dc1800`, `dc1000`) have `0x5a/70`, `71`, `05`, `06`, `0a`, `0b`, `0c`, `0e`, `ab` plus `0x0d/01`, `d2`, `d3`.

## 4. Firmware update runs over the same link

Command set `0x00`, 2.5 s timeout, 3 tries per step:

| Cmd | Payload | Step |
|---|---|---|
| `0x0c` | 8 zero bytes | get status (reply says loader or app) |
| `0x07` | 2 B | enter upgrade |
| `0x08` | 13 B: `00`, size u32 | start |
| `0x09` | 263 B: `00`, block index u32, length u16, 256 data bytes | data |
| `0x0a` | 17 B: `00`, MD5 | end |
| `0x0b` | 14 B | reboot |

Useful mainly as a warning: a device that answers `0x00/0x01` with a version older than the one bundled in the station may be offered an update.

## 5. Framing details from the parser

- Frames are 8–512 bytes. The parser hunts for `0x55`, checks the CRC8 over 4 bytes, then waits for the full length and checks the CRC16. On a bad CRC it drops one byte and resyncs.
- A reply is accepted only if command set and id match the request ("err expect cmd id and set" otherwise). Sequence numbers are not checked on this path.
- The same code also accepts DUML version 0 frames (8 bytes of overhead, no addresses), dispatched from a separate table.
