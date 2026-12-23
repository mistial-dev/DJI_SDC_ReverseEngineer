# DJI Power SDC port: what is known, and how to start building on it

Start here. This page collects what the firmware says about the SDC port on the DJI Power 500 (`dy201`)
and Power 1000 (`dy301`), points to the detailed notes, and lists what still needs a measurement.

Unofficial, not affiliated with DJI. DJI's firmware and secrets are not in this repository; the scripts
fetch and read your own copies.

## How sure is each claim

| Mark | Meaning |
|---|---|
| **F** | read from decompiled firmware; not run |
| **E** | firmware routine run in an emulator and the result checked |
| **C** | seen in a hardware capture ([elecblu-byte/dji-power-sdc-protocol](https://github.com/elecblu-byte/dji-power-sdc-protocol), upstream README) |

Nothing on this page has been tested by me on hardware. Almost everything is **F**. Treat it as a map of
what to measure, and start any experiment with a current-limited supply and a fuse: the port can deliver
12 A at tens of volts.

## The port in one paragraph

The station reads a resistor on the ID pin, decides what is plugged in, and then either supplies a fixed
voltage, talks to the device over a serial or SMBus link, or accepts power from it. Most devices use
DJI's DUML v1 frames at 115200 baud (`../duml.py`). Station address is `0xab`.

## ID pin table

Voltage on the ID pin, matched at ±50 mV. Resistor values assume a 10 kΩ pull-up to 3.3 V (**F** for the
voltages; the resistors are computed. 1 kΩ, 2.2 kΩ, 12 kΩ, 18 kΩ and 45 kΩ match the values the two
community READMEs report, of which 12 kΩ is a stated measurement).

| ID voltage | Resistor | Device | Link | Power 500 | Power 1000 |
|---|---|---|---|---|---|
| 0 mV | short | requested-voltage device | serial 9600, `AA` frames | no | from 16.10.00.71 |
| 300 mV | 1.0 kΩ | charger input: solar charger `0xeb`; on the Power 1000 also the larger chargers `0x4c`, `0x6c`, told apart by address | DUML | yes | yes |
| 600 mV | 2.2 kΩ | drone battery, SMBus | SMBus, slave `0x0b` | yes | yes |
| 1200 mV | 5.6 kΩ | network module (ESP32) | serial 921600, AT commands | no | from 16.10.00.69, port 2 only |
| 1500 mV | 8.2 kΩ | drone battery, serial | DUML, peer `0x0b` | yes | yes |
| 1800 mV | 12 kΩ | plain output "12 V" | none | yes | yes |
| 2100 mV | 18 kΩ | plain output "24 V" | none | yes | yes |
| 2400 mV | 27 kΩ | nothing implemented | | | |
| 2700 mV | 45 kΩ | expansion battery | DUML, type `0x17` | peer `0x4b`, no handler | from 16.10.00.69, port 1 only |
| 3000 mV | 100 kΩ | car charger `0x8b` (the community README expects 1 kΩ for the car adapter; not measured) | DUML | yes | yes |

Details: `NOTES-power500.md` section 1, `NOTES-power1000.md` "ID-pin table".

## Four ways to get power out of the port

### 1. Plain output (1800 mV or 2100 mV ID). Simplest.

No data link. The station ramps up from a 9 V probe and holds the output (**F**).

| ID | Default | Adjustable from the DJI Home app ("SDC voltage") |
|---|---|---|
| 1800 mV | 13.6 V, 12 A | accepted up to 13.60 V |
| 2100 mV | 24.0 V, 12 A | accepted up to 24.00 V |

The app setting travels as DUML `0x5a/0x63`, property `0x100b` ("xt60s"); layout in
`NOTES-power1000.md` "How the stored voltage is set". Seen in the Power 1000 only.

### 2. Requested-voltage device (0 mV ID). Most flexible, Power 1000 only.

The device sends the voltage and current it wants; the station sets its output to match (**F**).
No authentication. Current is capped at 12.0 A. No voltage limit was found in the firmware; the
converter's hardware ceiling is unknown. Frames, commands and a tested encoder: `sdc_aa.py`,
`NOTES-power1000.md` "Requested-voltage protocol".

```
python sdc_aa.py set 15.0 8.0      ->  aa 00 01 06 04 96 00 50 00 0f
```

Likely the Matrice 4D 240 W charging hub's protocol (it appears in the release that adds the hub).
That link is inferred from timing.

### 3. Pose as a drone battery (600 mV or 1500 mV ID). Works on both stations.

The battery reports a model name, a requested voltage and a requested current; the station follows
them (**F**). A per-model table caps current only. An unknown name gets nothing.

| Name | ID | Table voltage | Current cap | Below 15 °C | Auth |
|---|---|---|---|---|---|
| `WA233` | 600 mV | 17.0 V | 7.3 A | 4.0 A | no |
| `WA234` | 600 mV | 17.2 V | 7.6 A | 2.9 A | no |
| `WM260` | 600 mV | 17.6 V | 8.5 A | 4.0 A | no |
| `WA345` | 600 mV | 17.0 V | 12.0 A | 6.0 A | no |
| `PM320` | 1500 mV | 26.1 V | 9.0 A | 5.0 A | no |
| `WM630` | 1500 mV | 26.4 V | 7.7 A | 4.0 A | yes, see below |

- Serial batteries answer DUML set `0x0d`: `01` static (name), `02` dynamic, `03` cells, `04` barcode,
  `c0` charge info (requested voltage and current), `da` internal. Offsets: `NOTES-power500.md` section 2.
- SMBus batteries: requested voltage is command `0xea`, requested current `0xe8`; the rest are standard
  Smart Battery commands. List: `NOTES-power500.md` section 2.
- The station first applies 12 V (SMBus) or 24 V (serial) at 150 mA to wake the battery, and refuses to
  start if it sees voltage on the port with its own output off.
- Charging loop, ramp rates, stop conditions: `NOTES-power1000.md` "Charging loop".

`PM320` needs no authentication and has the highest voltage, so it is the natural first target.

### 4. Feed power in (300 mV or 3000 mV ID)

The charger answers `0x5a/01` static, `0x5a/02` dynamic, `0x5a/03` charge control (**F**, and **C** for
the car adapter). The 1 kW and 1.8 kW chargers use `0x5a/70` and `0x5a/71` instead (**F** + **C**).
Layouts: `NOTES-power500.md` section 3, `NOTES-newer-stations-and-chargers.md`.

## Addresses seen

| Address | Device |
|---|---|
| `0xab` | station |
| `0x0b` | drone battery |
| `0xeb` | solar charger ("DEV_MPPT") |
| `0x8b` | car charger ("DEV_CAR_CHGIN") |
| `0x4c` | large solar charger ("SUPER DEV_MPPT") |
| `0x6c` | 1 kW car charger ("DC1000") |
| `0x17` + index × 32 | expansion battery n in the chain (`0x5a/21`, `0x5a/22`) |

## Expansion batteries

2700 mV on port 1 starts a chain of up to five. Each battery reports the ID voltage of whatever is
plugged into its far side; behind the last one only the solar charger and the car charger are accepted
(**F**). The batteries' own command contents are not decoded: their firmware is encrypted.

## Firmware update over SDC

The station keeps the downloaded package and relays matching modules to accessories with `0x00/07`–`0c`
(**F**). A device that answers `0x00/01` with an older version than the station holds may be offered an
update. `NOTES-power500.md` section 4.

## Keys and secrets

Nothing secret is stored here. Each item can be recovered from your own copies:

| Item | What it does | How to get it | Checked |
|---|---|---|---|
| Firmware-server salt | signs download requests for `dy201`, `dy302`, `dy303`, `dy401`, `dy411`; decrypts nothing | `da2_salt.py` on DJI Assistant 2 (Power Series) | used for every download |
| Power 1000 firmware | no secret needed | `power1000_fetch.py` | downloads verified |
| `WM630` battery key (16 bytes) | lets a charger answer a `WM630` battery's challenge | `battery_key.py` on a `dy201` or `dy301` main-board image | **E** |

`WM630` authentication: the station requests a 32-byte challenge (`0x0d/0x23`, sub-command `"00"`),
returns `AES-128-ECB-encrypt(key, challenge)` (sub-command `"10"`), and the battery then sets the
"charger authenticated" flag in its `0x0d/c0` reply. The cipher and mode are **E**: the station's own
routine, run in an emulator on a known input, gives exactly standard AES-128-ECB with that key. The key
is identical in every Power 500 and Power 1000 main-board version examined. Not tested on a battery.

Not available: the image encryption key (`UFIE`) for the Power 2000, Power 1000 V2 and Power 1000 Mini
main boards, and every battery-management image. See `NOTES-newer-stations-and-chargers.md`.

## Open questions, with the measurement that would answer each

1. **Does any of this hold on hardware?** Capture a `PM320` session from plug-in and compare with
   `NOTES-power500.md` section 2.
2. **Voltage ceiling of the port.** With a requested-voltage or battery emulator and no load, step the
   request up and read the output. The Power 500 notes suggest 3–36 V from the converter part.
3. **Is the 0 mV protocol the Matrice 4D hub?** Capture the hub's data line on a Power 1000 at 9600 baud
   and run it through `sdc_aa.frames()`.
4. **Reply contents of `AA` commands 1, 4 and 5** beyond the first two status fields.
5. **240 W adapter with Mini SDC output** (variable 11.2–17.6 V over one data line, reported in
   o-gs/dji-firmware-tools issue 516). Is it the same `AA` protocol? One capture would tell.
6. **Does the station accept `0x5a/0x63` from an SDC port,** or only from the app link?
7. **Power 1000 V2 / Mini / 2000.** Their main boards are encrypted. Do they use the same ID table?
   Measuring ID voltages against the table above is the cheap check.
8. **Second current limit in the battery table.** No use found in the code.
9. **2400 mV ID.** Reserved, or used by a product not in these images?

## Files

| File | Purpose |
|---|---|
| `README.md` | download and unpack firmware, step by step |
| `NOTES-power500.md` | Power 500: device table, batteries, charger input, update relay, framing |
| `NOTES-power1000.md` | Power 1000: firmware source, device table, charging loop, outputs, `AA` protocol |
| `NOTES-newer-stations-and-chargers.md` | Power 2000 family, 1 kW / 1.8 kW chargers, what is encrypted |
| `../duml.py` | DUML v1 encode / decode with self-test |
| `sdc_aa.py` | `AA` frame encode / decode with self-test |
| `da2_salt.py`, `da2_pull.py`, `da2_fw.py`, `fw_unpack.py` | signed-server download and unpack |
| `power1000_fetch.py` | Power 1000 download and unpack |
| `initdata.py` | unpack an image's compressed initialised data |
| `battery_key.py` | read the `WM630` key from your own image |
| `cmdtab.py`, `fn.py`, `ghidra_scripts/DecompileAll.java` | find command tables, decompile, read single functions |

Function addresses in the notes refer to the image version named at the top of each file.
