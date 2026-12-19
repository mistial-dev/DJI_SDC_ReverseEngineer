# DJI Power 1000 (dy301) main board: firmware source, SDC device table, charging loop

Read from the firmware only. Nothing here has been tested on hardware. Function addresses are for
main board (module 1105) v16.10.00.72, raw image loaded at 0x08010000.

## Getting the firmware

The original Power 1000 is not on the signed `/getfile` API used for the other stations (the server
answers "can't find the record" for `dy301`). DJI Assistant 2 (Power Series) uses a second, unsigned
path, visible as the format string `https://mydjiflight.dji.com/links/links/%1` in
`DJIChargingCaseService.dll`:

    https://mydjiflight.dji.com/links/links/dy301   ->  302 to a JSON list "versionlist_dy301"

Each entry has a `url` for one package. No signature and no account are needed.
`power1000_fetch.py <out_dir>` downloads the list and all packages and unpacks them.

| Package | Date | Main board |
|---|---|---|
| 01.00.06.00 | 2024-07-29 | 16.01.01.75 |
| 01.00.15.00 | 2025-01-15 | 16.10.00.69 |
| 01.00.16.00 | 2025-03-18 | 16.10.00.71 |
| 01.00.17.00 | 2025-07-18 | 16.10.00.72 |
| 01.00.18.00 | 2026-07-29 | 16.10.00.72 |

Package format: 0x76-byte header (magic `78 56 34 12`, "DJI", "dy301"), then a plain tar with one file
per module. Module files use the `A5 5A 55 AA` header that `fw_unpack.py` already handles.

| Module | Content | Readable |
|---|---|---|
| `center-app-1105` | main board, load 0x08010000 | yes |
| `center-bl-1105` | main board bootloader | yes |
| `bat-app-1100/1101`, `pj2_bat` | battery management | no (encrypted) |
| `inv-app-1001/1002/2000` | inverter | not examined |
| `mppt-app-2107`, `vac-app-2104` | solar charger, car charger | same modules as in the Power 500 package |
| `smppt-app-2102`, `svac-app-1203` | larger solar charger, 1 kW car charger ("dc1000") | yes |

Initialised RAM data is compressed in the image. `initdata.py <image> 08010000` unpacks it by running
the image's own startup decompressor in Unicorn.

## ID-pin table

Oldest version (16.01.01.75): the same 8 entries as the Power 500.
From 16.10.00.69 on: 10 entries at 0x0803c1a0 (s16, mV), matched at +/-50 mV in `FUN_0802f52c`.
Type number = index + 1. Per-type link setup is `FUN_0802fce8`, per-type handling is `FUN_0802f468`.

| Type | ID voltage | Link | Handling |
|---|---|---|---|
| 1 | 0 mV | mode 3 | sets a flag only; not identified |
| 2 | 300 mV | serial, peer 0xeb | charger input (`FUN_0801c760`) |
| 3 | 600 mV | SMBus | battery charging, models WA233 / WA234 / WM260 / WA345 |
| 4 | 1200 mV | serial | second port only: 24.0 V supplied; on the first port it raises a fault bit. Not identified |
| 5 | 1500 mV | serial | battery charging, models PM320 / WM630 |
| 6 | 1800 mV | none | supplied output, default up to 13.6 V, 12 A |
| 7 | 2100 mV | none | supplied output, default 24.0 V, 12 A |
| 8 | 2400 mV | none | no handler |
| 9 | 2700 mV | serial | first port: starts a chained-device check (log text "extbat"); otherwise no handler in the charging task |
| 10 | 3000 mV | serial, peer 0x8b | charger input (`FUN_0801c760`) |

The 0 mV and 1200 mV entries arrived with 16.10.00.69, the same version that added the strings
"SUPER DEV_MPPT" and "DC1000" and DJI's release note for the 1.8 kW chargers.

The upgrade relay (`FUN_08030ac8`) probes peers 0x4c ("SUPER DEV_MPPT"), 0xeb ("DEV_MPPT"),
0x6c ("DC1000") and 0x8b ("DEV_CAR_CHGIN"), and refuses to upgrade the first and third on the second port.

## Battery table

Six 10-byte entries at 0x0803c150: `{u16 index, u16 voltage mV, u16 limit A, u16 limit B, u16 cold limit}` (mA).

| Model | ID type | Voltage | Limit A | Limit B | Cold limit |
|---|---|---|---|---|---|
| WA233 | 600 mV | 17000 | 7300 | 6300 | 4000 |
| WA234 | 600 mV | 17200 | 7600 | 6300 | 2900 |
| WM260 | 600 mV | 17600 | 8500 | 7000 | 4000 |
| PM320 | 1500 mV | 26100 | 9000 | 7000 | 5000 |
| WM630 | 1500 mV | 26400 | 7700 | 6700 | 4000 |
| WA345 / wa345 | 600 mV | 17000 | 12000 | 6700 | 6000 |

The model is chosen by comparing the battery's reported name (`FUN_08023bd0`, `FUN_08034908`). A name
that matches none gets no entry and no charging. In the charging code I found uses of limit A and the
cold limit only. I found no use of the table voltage or of limit B.

## Charging loop (`FUN_080174e0`, shared by both battery types)

Inputs come from the battery each cycle:

| Value | SMBus battery | Serial battery |
|---|---|---|
| requested voltage | command 0xea | charge reply |
| requested current | command 0xe8 | charge reply |
| pack voltage, temperature | commands 0x09, 0x08 | dynamic reply |

Before any output:

1. Wake: 12.0 V (SMBus type) or 24.0 V (serial type), 150 mA limit, while polling for a reply (`FUN_080175d4`).
2. The port must be free of voltage: after 1 s the port voltage is measured with the output off; a
   voltage above the threshold sets a fault and stops (`FUN_08030508`).
3. WM630 only: authentication (below) must have passed.
4. The battery's status bits must allow charging (`FUN_08024ca4`).

Current target (`FUN_08022616`), from battery temperature with hysteresis:

| Battery temperature | Target |
|---|---|
| below 15.0 C (until above 18.0 C) | min(requested current, cold limit) |
| 15.0 to 45.0 C | min(requested current, limit A) |
| above 45.0 C (until below 42.0 C) | WA233 and WA234: 4200 mA fixed; others: min(requested current, limit A) |

Voltage target (`FUN_0802268a`):

1. Start at pack voltage + 200 mV.
2. If current stays under 1.0 A for 2 s, add 100 mV per second until the requested voltage is reached.
3. Then regulate: while a second battery-reported voltage is more than 20 mV under the requested voltage, the output is
   less than 1.5 V above the pack, and current is more than 100 mA under target, add 50 mV per second.
   If that reported voltage is more than 50 mV over the requested voltage, subtract 20 mV per second.
4. Never below 9.0 V. One battery flag forces pack voltage + 500 mV.

So the output follows the voltage and current the battery asks for. The per-model table limits current only.

End of charge: state of charge above 98 % with current under 1.0 A, or the battery's "full" bit. The output is then switched off.

Output stage (`FUN_0803024c`): voltage is written to register 0 and current to register 2 of the port's
converter over I2C, followed by register 0x23 = 0xaa. The measured output is compared with the target;
repeated mismatch triggers up to three restarts at 9.0 V / 5.0 A and then a fault.

## Supplied outputs (types 6 and 7)

`FUN_08019896` and `FUN_080199b2` read a stored voltage and current for the output:

| Type | Stored voltage accepted | Default | Current |
|---|---|---|---|
| 6 (1800 mV) | 1 to 13600 mV | staged start 8.0 V, 9.0 V, 11.5 V, then 13.6 V | up to 12000 mA |
| 7 (2100 mV) | 1 to 24000 mV | 24000 mV | up to 12000 mA |

### How the stored voltage is set

The stored values are written by `FUN_0802a9b8`, reached from the station's property-set command.

- Command: DUML `0x5a/0x63` (handler `FUN_08024b3e`). It is refused unless the station holds an
  auth token (the check is a non-empty token string; log text "(auth):not token").
- Payload: 16-byte header (the u16 at offset 0 is echoed in the reply), then items
  `{u16 property id, u16 length, data}`.
- Property `0x100b` is named "xt60s": 54 bytes, two 27-byte elements, each wrapped as its own
  `{u16 id, u16 length, data}` item. Only the first element is applied.

| Element offset | Size | Meaning |
|---|---|---|
| 0 | 1 | cable kind as reported by the station: 0x0b or 0x0c |
| 1 | 1 | port number, 1 or 2 |
| 2 | 1 | channel: 1 = the 1800 mV output type, 2 = the 2100 mV output type |
| 3 | 12 | voltage range `{u32 max, u32 min, u32 value}`, units of 10 mV |
| 15 | 12 | second range `{u32 5000, u32 0, u32 value}`; stored and reported, not used by the output code I read |

The setter uses offset 2, the value at offset 11 and the value at offset 23. Current is always stored as 12000 mA.

The range the station reports to the app (`FUN_08024904`):

| Channel | Reported range | What the output code accepts |
|---|---|---|
| 1 | 11.00 to 14.40 V | 1 mV to 13.60 V; anything higher falls back to 13.60 V |
| 2 | 22.00 to 28.80 V | 1 mV to 24.00 V; anything higher falls back to 24.00 V |

The setter itself has no range check. The start-up ramp begins at 9.0 V, so I expect a practical
floor of 9.0 V; that is not confirmed.

The Android app (DJI Home 1.7.5, `libapp.so`) contains matching names: `xt60s`, `sdc_voltage`,
`sdc_voltage_setting`, `xt60_dc_power_setting` and the text key
`charge_discharge_setting_sdc_voltage_title`. So this is the app's "SDC voltage" setting.

Not established: whether the station accepts `0x5a/0x63` when it arrives on an SDC port, or only
from the app link. Other properties in the same table: `charge_limit` (0x1005), `car_charges`
(0x100a), `display` (0x100c), `power_sw` (0x100d), `rules` (0x100e).

Both types start with a probe at 9.0 V and require 8.5 to 9.5 V and under 10 A before ramping in 1 V steps.

## Battery authentication

Serial batteries named WM630 are authenticated before charging (`FUN_0803a278`, `FUN_0801641c`):
command 0x0d/0x23, sub-command "00" fetches a 32-byte challenge, the station encrypts it and returns
it with sub-command "10". After ten failed attempts the port stays off. The 16-byte key is in the
compressed initialised data. It is identical in all four Power 1000 main-board versions and in the
Power 500. The key is not included here.
