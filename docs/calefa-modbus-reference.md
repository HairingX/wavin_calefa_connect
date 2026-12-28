# Wavin Calefa II: Modbus reference

What is known about the Modbus interface of the Wavin Calefa II controller DHW-212 V ITC, and how
sure each value is. Wavin publishes no register map for the Calefa II. Its Sentio Modbus manual
(`docs/Sentio_ModbusManual_EN_20240809.pdf` in `wavin_sentio_connect`) describes the Location
block and the DHW 201 block for the older Calefa controller; the Calefa II answers the same
addresses for most of them, and uses its own layout everywhere else.

## All registers

`docs/calefa-registers.csv` lists every address the full scan of firmware 2.12 found (1200), with
the value read on 2026-12-19, its meaning, type and level where known. The serial number is left
out.

## Wavin's documents

- Installation guide Calefa II V (Danish): https://mediahub.wavin.com/m/618f2462521fdbbb/original/Installationsvejledning-Calefa-II-V.pdf
- Brochure Calefa II: https://mediahub.wavin.com/asset/4a78970e-0abd-41fa-a15b-3ca047df61d1/Calefa-II-brochure-2026.pdf
- Sentio connected to Calefa, DHW-201 only (Danish): https://mediahub.wavin.com/asset/175c2dac-e482-4a04-86f8-cd284f369f20/Sentio-sammenkoblet-med-Calefa.pdf
- Sentio Modbus manual: https://mediahub.wavin.com/asset/efc42c92-8116-425c-a4ba-d9d27c0b6c38/Sentio-Modbus-Manual-EN.pdf
- Calefa II support page with firmware and release notes: https://wavin.com/dk/da/s/C05_F027_S304/calefa-ii/s

## Levels

| Level | Meaning |
|---|---|
| Verified | Read on a Calefa II, and the meaning checked against the unit (its display, a draw of hot water, a change of a setting). |
| Measured | Read on a Calefa II; the meaning comes from the Sentio manual or a report, and is not yet checked against the unit. |
| Reported | Reported online by an owner of a Calefa II DHW-212 V ITC on firmware 2.12, read over the RS-485 port; not read by us. |
| Test | A guess, or sources that disagree on what the register holds. |

The library has three levels, which its `Certainty` names and `Level` chooses between. Verified is
`VERIFIED`; Measured and Reported are both `REPORTED`, "documented"; Test is `INFERRED`. A value is
raised to Verified only when it has been seen to follow the unit's display, a draw of water or a
change of a setting, and an alarm bit only when it has been read on while its fault showed.

## The units this is based on

- Calefa II DH unit V 40-40 H ITC (DHW-212 V ITC), read over its LAN port on firmware 2.6 and,
  the same evening, 2.12 (2026-12-19).
- A Calefa II DHW-212 V ITC on firmware 2.12, read over its RS-485 port by its owner.

## Connection

| What | Value | Level |
|---|---|---|
| LAN | Modbus TCP server once the unit has a network cable in the LAN port under its display (DHCP). | Verified |
| TCP port | Not 502. One unit's own port, in 10000-19999, found by scanning: 1 followed by the last four digits of its serial number (IR 15-16). It stayed the same across a firmware update and the restart it caused. Whether every unit follows the serial number, and whether the port is the same after a power cut, is not known. | Verified (one unit) |
| Unit id | 1 | Verified |
| RS-485 | Port RJ-M on the controller board is a Modbus RTU server, 9600 8N1, address 1 (19200 is also offered in the menu). RS-485 on pins 4 (B) and 5 (A), ground on 8. Port RJ-B is the internal bus at 57600 bps and must not be used. Some RJ pins carry 24 V. | Reported |
| Function codes | FC02, FC03 and FC04 read; FC06 writes a single register (the display follows at once). FC01 is not supported. | FC02-04 Verified; FC06 Verified over TCP for HR 7501, the display following it Reported; FC01 Reported |
| Addresses | The raw 0-based PDU address is the number in this document and in the Sentio manual: no -1 offset. | Verified |
| Invalid address | A read that touches one address the unit does not have fails as a whole with exception 2. Read only inside the valid ranges. | Verified |
| Temperatures | Signed 16-bit, x 0.01 °C. `32767` means not available (no sensor, or no value yet). | Verified |
| Speed | A full poll of about 1200 values takes 4.5 s over RS-485 at 9600 bps. | Reported |

## Valid ranges

Firmware 2.12: a full scan of every address of all four tables over TCP (2026-12-19), by blocks
split wherever the unit answered exception 2. It found no address outside these ranges, and no
other error. The coil table (FC01) answers exception 1, illegal function, on every address.

| Table | Firmware 2.12 (full scan) | Firmware 2.6 (partial scan) |
|---|---|---|
| Discrete (FC02) | 1-5, 6503-6517, 7301-7302, 7304-7310, 7501-7512, 7701-7706 (47) | 1-5, 7701-7706 read as blocks |
| Holding (FC03) | 3-43, 50, 6501-6519, 6521-6538, 7301-7306, 7501-7525, 7701-7724, 10001-10041, 10046, 10050-10061, 10063-10190 (316) | 3-33, 35-42, 50, 6501-6519, 6521-6536, 7301-7304, 7501-7525, 7701-7725, 10001-10019 |
| Input (FC04) | 1-2, 10-27, 6502-6515, 7301-7310, 7501-7511, 7701-7724, 10001-10011, 10017-10728, 12801-12807, 12901-12904, 12911-12914, 12921-12924, 12931-12934, 12941-12944, 12951-12954, 12961-12964 (837) | 1-2, 10-24, 6502-6515, 7301-7309, 7501-7511, 7701-7707, 10001-10011, 10017-10019 |

The firmware 2.12 ranges are the same as those reported for another unit on 2.12. On 2.6 only the
ranges near the known blocks were scanned.

## Identity and system (Location block)

| Address | Meaning | Value read | Level |
|---|---|---|---|
| IR 1 / 2 | Address space major / minor version | 1 / 1 (the Sentio manual says 3 / 1 for a CCU-208) | Measured |
| IR 10 | Device type. The manual lists 1 CCU-208 and 2 DHW-201 (Calefa); the Calefa II reports 3. | 3 | Verified |
| IR 11 | Hardware version | 8 | Measured |
| IR 12 / 13 | Software version major / minor | 2 / 6, then 2 / 12 after the update; matches the firmware sticker and the release | Verified |
| IR 14 | Serial number prefix | 1530 | Verified |
| IR 15-16 | Serial number, uint32 | (not written down) | Measured |
| IR 19 | A temperature, about 32-42 °C; board or internal | 42.00 (2.6), 40.20 (2.12) | Test |
| IR 20 / 21 / 22 | Outdoor temperature: actual / filtered / averaged (from the wireless outdoor sensor). The manual's IR 20 is Heating/Cooling mode: the Calefa differs. | 4.64 / 4.48 / 4.56 °C on 2.6; `32767` / 0 / 0 right after the update to 2.12, while the unit updated its peripherals | Measured; Reported |
| IR 24 | 3600 | 3600 | Test (time zone offset?) |
| IR 27 | Uptime, s, updated every 60 s | 120 right after the update | Reported; consistent |
| DI 1 / 2 | Aggregated warning / error for the whole unit | DI 1 on right after the update, off before | Measured |
| HR 3 | Modbus slave address | 1 | Verified |
| HR 4-5 | Baud rate, uint32 | 19200 | Measured |
| HR 6 | Modbus mode (manual: 0 disabled, 1 read only, 2 read/write, 3 write with password) | 2 | Measured |
| HR 7 / 8 | Parity (0 none) / stop bits | 0 / 2 | Measured (2 is not in the manual's list) |
| HR 10-25 | Location name, 2 characters per register, big-endian | "Location" | Verified |
| HR 26 / 27 | Standby / Vacation | 0 / 0 | Measured |
| HR 28-29 | Clock, uint32 epoch in local time, not UTC | | Reported |
| HR 32 | Time zone offset, s | 3600 | Reported; consistent |
| HR 38 | Heating stops above this outdoor temperature | 19.00 °C, as the display shows | Verified |

## Hot water (DHW block, 65xx)

These follow the Sentio manual's DHW 201 block unless noted.

| Address | Meaning | Value read | Level |
|---|---|---|---|
| IR 6502 | State. Manual: 1 idle, 2 heating (tapping), 3 bypass, 4 blocked. Reported on the Calefa II: 2 idle, 1 tapping. | 0 idle, 1 while hot water runs | Verified for 0 and 1, which differ from the manual |
| IR 6503 | Blocking source | 0 | Measured |
| IR 6504 | Circulation state: 0 none, 1 idle, 2 on | 0 | Measured |
| IR 6505 | Hot water outlet temperature (T4) | 33.70-33.80 °C idle | Verified by a draw of hot water; Reported |
| IR 6506 | District heating inlet temperature (T5) | 57.20 °C | Verified by a draw of hot water; Reported |
| IR 6507 | District heating return (T6) | 34.00 °C | Verified by a draw of hot water; Reported |
| IR 6508 | Manual: pressure of the secondary system | 90 | Test (the reported heating pressure is IR 7310) |
| IR 6509 | Cold water temperature (T3); warms up inside the unit when no water runs | 38.50 °C idle | Verified by a draw of hot water; Reported |
| IR 6510 | Cold water flow, l/h (about 405 while a tap runs, 0 otherwise) | 0 | Verified by a draw of hot water; Reported |
| IR 6511 | Hot water valve opening, x 0.01 % | 0 | Reported |
| IR 6512 | Manual: boost pump state | 3 | Test (3 is not in the manual's list) |
| IR 6513 | Regulator phase (4 idle, 2 then 3 while tapping) | 0 | Reported |
| IR 6514 | Constant | 1050 (another unit: 830) | Test |
| DI 6503-6512 | Manual: low energy, temp high, motor failure, DHI/DHO/DHW/DCW sensor failures, pressure high/low/critical low | all off | Measured |
| DI 6513-6517 | Reported on the Calefa II: no secondary pressure, pressure sensor failure, flow sensor failure, DHI frost protection, DHW motor stuck. The manual has flow sensor failure at 6513 and nothing after it. | all off | Measured |
| HR 6501-6516 | Name | | Reported |
| HR 6517 | Mode: 0 schedule, 1 adaptive schedule, 2 eco, 3 comfort | 2 | Measured |
| HR 6518 | Display access level (16 user, 32 installer) | 32 | Verified |
| HR 6519 | Block request (blocks heating and bypass) | 0 | Measured |
| HR 6521 | Hot water setpoint; FC06 write tested by the reporter | 53.00 °C | Verified; Reported |
| HR 6522 | Bypass temperature | 40.00 °C | Verified |
| HR 6523 | Circulation pump present | 0 | Measured |
| HR 6524 | Circulation inlet temperature | 45.00 °C | Measured |
| HR 6525 / 6526 | Exclude from vacation / standby | 1 / 1 | Test (the manual and the report disagree) |
| HR 6527 | Boost pump mode | 1, while the display said there is no boost pump | Test (the manual and the report disagree) |
| HR 6534 / 6535 | Lowest and highest hot water setpoint; not in the manual | 30.00 / 60.00 °C, as the display shows | Measured |
| HR 6528-6533, 6536-6538 | Not in the manual (6529: hot water valve target position, x 0.01 %) | 6530 = 88, 6532 = 500, 6536 = 300 | Reported / Test |

## Room settings (75xx)

| Address | Meaning | Value read | Level |
|---|---|---|---|
| HR 7501 | Selected room setpoint. FC06 write tested by the reporter, and by us over TCP: 22.00 showed in IR 7510 within a second and lowered the heating inlet target (IR 7703) from 36.99 to 35.79 °C; 23.00 put both back | 23.00 | Verified; write tested over TCP |
| HR 7502 / 7503 / 7504 | Presets eco / comfort / extra comfort | 18.00 / 23.00 / 24.50, as the display shows | Verified |
| IR 7510 / 7511 | Active room setpoint; 7510 followed a write of HR 7501 | 23.00 / 23.00 | Verified (7510); Reported (7511) |
| DI 7501-7512 | Unknown; all on | all on | Test |

## Heating circuit (73xx, 77xx)

This is not the layout of the Sentio manual's ITC or HCC blocks.

| Address | Meaning | Value read | Level |
|---|---|---|---|
| IR 7301 | Heating active (1/0) | 1 (2.6), 0 (2.12) | Reported |
| IR 7304 | Heating valve opening / heat demand, x 0.01 % (same as IR 7706 and HR 7302) | 9522 | Reported |
| IR 7310 | Heating circuit pressure, x 0.01 bar (matches the display) | 0.60 bar right after the update | Verified |
| IR 7701 | Heating inlet temperature (T2) | 34.20-35.40 °C | Verified; Reported |
| IR 7702 | Heating exchanger primary return (T1). The radiator / floor return has no sensor. | 26.60-28.50 °C | Measured; Reported |
| IR 7703 | Heating inlet target (heat curve output) | 39.46 °C on 2.6; `32767` right after the update, while the outdoor temperature was missing | Reported |
| IR 7705 | Heating pump running (1/0) | 0 while the high-temperature cut-off had stopped the heating, 1 while heating and 1 while the heating merely paused, as the display's PUM showed OFF, ON and ON; 0 while hot water ran for a long time | Verified |
| IR 7704 | Pump demand | 1; 255 while the high-temperature cut-off had stopped the heating; 0 while hot water ran for a long time | Test |
| HR 7304 (also 7303, 10015) | Pump speed, %: they go to 0 and back in the same read as IR 7705 | 95 (100, 9500) | Test |
| IR 7707 (also 7502, 7504, 7506) | What blocks the heating. The codes are those of the Sentio manual: 9 is its high-temperature cut-off, 4 its low energy | 0; 9 while the display said the high-temperature cut-off blocked; 4 while hot water ran for a long time | Measured: 0 and 9 are checked against the display, no other code |
| IR 7706 | Heating valve opening, x 0.01 % | 9527 | Reported |
| HR 7701 | Heat curve slope, x 0.1; FC06 write tested by the reporter | 6 (0.6), as the display shows | Verified |
| HR 7703 | Second copy of the slope | 10 on 2.6, 6 on 2.12 | Reported |
| HR 7705 | Heating offset, the display's parallel shift; it went from 0 to 200 as the display was set to +2 | 200 (2.00 °C) | Verified |
| HR 7706 | Heat curve minimum inlet temperature | 31.00 °C on 2.6, 25.00 °C (the factory value) right after the update, as the display shows | Verified |
| HR 7707 | Heat curve maximum inlet temperature; the display follows a write over TCP, and the register a change on the display | 45.00 °C | Verified |
| HR 7708 / 7709 | Regulator P gain x 0.1 / I time | 15 / 20, as the display shows (1.5 and 20) | Verified |
| HR 7710 / 7712 | High-temperature cut-off: how far above the maximum inlet it counts from, x 0.01 K, and the K·s at which it trips. The display shows 5 and 2500, and the cut-off tripped at about 2,480 K·s above maximum + 5 K | 500 / 2500 | Measured |
| HR 7713 | Return limiter mode (2 maximum?) | 2 | Test |
| HR 7714 / 7715 | Return limiter minimum limit / gain? | 40.00 / 20 | Test |
| HR 7716 | Return limiter maximum temperature | 39.00 °C, as the display shows | Verified |
| HR 7717 | Return limiter gain at the maximum, signed x 0.1 | -20 (-2.0), as the display shows | Verified |
| HR 7718 | Return limiter priority over inlet temperature, 0 off / 1 on | 0 | Reported |
| DI 7701 | Heating inlet sensor failure (HS) | off | Measured |
| DI 7702 | Heating exchanger primary return sensor failure (HR, T1) | off | Measured |
| DI 7703 | Outdoor sensor failure | on right after the update, while the outdoor temperature was missing; off once it was back | Verified |
| DI 7704 | Heating motor failure | off | Measured |
| DI 7705 | High-temperature cut-off (HTCO), the display's code 29 | off; on while the display said the high-temperature cut-off blocked the heating | Verified |
| DI 7706 | Heating inlet frost protection | off | Measured |
| DI 7308 | Heating pressure critically low, the display's warning 45 | on while IR 7310 read 0.7 bar, off at 0.8 bar | Verified |
| HR 7702 | Heat curve type: 0 manual, 2 floor heating; the Sentio manual adds 1 calculated and 3 radiators | 2, then 0 as the type was changed on the display | Verified |

The heating hysteresis and offset in the display change no register.

## Thermistor inputs (128xx)

| Address | Meaning | Value read (2.12) | Level |
|---|---|---|---|
| IR 12801 | T1 heating exchanger primary return | 28.40-28.50 °C | Measured; Reported |
| IR 12802 | T2 heating inlet | 35.30-36.30 °C | Measured; Reported |
| IR 12803 | T3 cold water | 37.60-37.80 °C | Measured; Reported |
| IR 12804 | T4 hot water outlet | 32.50-37.90 °C | Measured; Reported |
| IR 12805 | T5 district heating inlet | 52.00-56.60 °C | Measured; Reported |
| IR 12806 | T6 district heating return | 35.10-35.20 °C | Measured; Reported |
| IR 12807 | T7, not connected | `32767` | Measured |
| IR 129x1-129x4 | Per sensor x = 0-6: temperature, ADC count (12-bit; lower is hotter; 4090 open), status word, signed offset | | Reported |
| IR 10001-10006 | The same six temperatures in another order (T1, T2, T3, T4, T5, T6) | | Measured |

## What the library reads

The library reads only the registers below, each with the key of its point and the level above;
a point at the level Test is read only by a client created at the Test level. It reads a
register only when the firmware the unit reports (IR 12 / 13) is known to have it, by the valid
ranges above; on a firmware not in that table, or when the version cannot be read, only the
addresses every firmware in it has. A read never spans an address no point needs, and asks for
at most 125 registers or 2000 discrete inputs, as the full scan did.

It writes only the registers whose values are known, each with a single register write (FC06)
to the register it reads:

- the numbers whose range Wavin's installer guide for the Calefa II V gives (its table "Manuel"):
  the room temperature and its eco, comfort and extra comfort presets, 10-30 °C; the heat curve
  slope, 0.1-4.0; the minimum and maximum inlet temperatures, 20-55 °C; and the return limiter's
  maximum temperature, 30-85 °C. The guide's "20/55 °C" for the inlet is read as the span of both
  the minimum and the maximum. Its one-pipe row gives 50/75 °C, so the unit itself can hold a
  maximum above 55 °C; the library keeps to 20-55 °C on purpose;
- the on/off settings the Sentio manual gives the values 0 and 1: standby, vacation and the hot
  water block request;
- the return limiter priority, 0 off / 1 on: from the report, and from the Sentio manual's
  equivalent for its own controller, "Return temp max limiter - Priority over inlet" (0
  NO_PRIORITY, 1 PRIORITY);
- the hot water mode, one of the four the Sentio manual lists.

A write of a room preset reads the active room target again, as a write of the room temperature
does; a write of the minimum or maximum inlet temperature reads the heating inlet target again.

Every other register is read only, as no range is known for it. Three are read only although
their values are documented, as a report contradicts what they mean: HR 6527, which the Sentio
manual names the boost pump mode and the report on the Calefa II its flow sensor type, and
HR 6525 / 6526 (see Not yet known). Only the room temperature has been written to a unit over
TCP.

| Key | Register | Level | Written, range |
|---|---|---|---|
| `datapoint_major` | IR 1 | Verified |  |
| `datapoint_minor` | IR 2 | Verified |  |
| `device_type` | IR 10 | Verified |  |
| `hardware_major` | IR 11 | Verified |  |
| `software_major` | IR 12 | Verified |  |
| `software_minor` | IR 13 | Verified |  |
| `serial_number_prefix` | IR 14 | Verified |  |
| `serial_number` | IR 15-16 | Verified |  |
| `outdoor_temp` | IR 20 | Verified |  |
| `outdoor_temp_filtered` | IR 21 | Measured |  |
| `outdoor_temp_averaged` | IR 22 | Measured |  |
| `modbus_mode` | HR 6 | Measured |  |
| `location_name` | HR 10-25 | Verified |  |
| `standby_enable` | HR 26 | Measured | off/on |
| `vacation_enable` | HR 27 | Measured | off/on |
| `system_warning` | DI 1 | Verified |  |
| `system_error` | DI 2 | Measured |  |
| `active_fault_code` | IR 10670 | Verified |  |
| `dhw_state` | IR 6502 | Verified |  |
| `dhw_blocking_source` | IR 6503 | Measured |  |
| `dhw_circulation_state` | IR 6504 | Measured |  |
| `dhw_temp` | IR 6505 | Verified |  |
| `dhw_source_inlet_temp` | IR 6506 | Verified |  |
| `dhw_source_return_temp` | IR 6507 | Verified |  |
| `dhw_cold_water_temp` | IR 6509 | Verified |  |
| `dhw_cold_water_flow` | IR 6510 | Verified |  |
| `dhw_valve_position` | IR 6511 | Reported |  |
| `dhw_boost_pump_state` | IR 6512 | Test |  |
| `dhw_regulator_phase` | IR 6513 | Reported |  |
| `dhw_mode` | HR 6517 | Measured | schedule, adaptive schedule, eco, comfort |
| `dhw_access_level` | HR 6518 | Verified |  |
| `dhw_block_request` | HR 6519 | Measured | off/on |
| `dhw_temp_set` | HR 6521 | Verified |  |
| `dhw_temp_min` | HR 6534 | Measured |  |
| `dhw_temp_max` | HR 6535 | Measured |  |
| `dhw_bypass_temp` | HR 6522 | Verified |  |
| `dhw_circulation_pump_present` | HR 6523 | Measured |  |
| `dhw_circulation_inlet_temp` | HR 6524 | Measured |  |
| `dhw_exclude_from_vacation` | HR 6525 | Test |  |
| `dhw_exclude_from_standby` | HR 6526 | Test |  |
| `dhw_boost_pump_mode` | HR 6527 | Test |  |
| `dhw_low_energy` | DI 6503 | Measured |  |
| `dhw_temp_high` | DI 6504 | Measured |  |
| `dhw_motor_failure` | DI 6505 | Measured |  |
| `dhw_source_inlet_sensor_failure` | DI 6506 | Measured |  |
| `dhw_source_return_sensor_failure` | DI 6507 | Measured |  |
| `dhw_sensor_failure` | DI 6508 | Measured |  |
| `dhw_cold_water_sensor_failure` | DI 6509 | Measured |  |
| `dhw_pressure_high` | DI 6510 | Measured |  |
| `dhw_pressure_low` | DI 6511 | Measured |  |
| `dhw_pressure_critical_low` | DI 6512 | Measured |  |
| `dhw_no_secondary_pressure` | DI 6513 | Measured |  |
| `dhw_pressure_sensor_failure` | DI 6514 | Measured |  |
| `dhw_flow_sensor_failure` | DI 6515 | Measured |  |
| `dhw_source_inlet_frost_protection` | DI 6516 | Measured |  |
| `dhw_motor_stuck` | DI 6517 | Measured |  |
| `room_temp_set` | HR 7501 | Verified | 10-30 °C |
| `room_temp_eco` | HR 7502 | Verified | 10-30 °C |
| `room_temp_comfort` | HR 7503 | Verified | 10-30 °C |
| `room_temp_extra_comfort` | HR 7504 | Verified | 10-30 °C |
| `room_temp_target_active` | IR 7510 | Verified |  |
| `heating_active` | IR 7301 | Reported |  |
| `heating_pressure` | IR 7310 | Verified |  |
| `heating_supply_temp` | IR 7701 | Verified |  |
| `heating_exchanger_primary_return_temp` | IR 7702 | Measured |  |
| `heating_supply_temp_target` | IR 7703 | Reported |  |
| `heating_blocking_source` | IR 7707 | Measured |  |
| `heating_pump_running` | IR 7705 | Verified |  |
| `heating_pump_demand` | IR 7704 | Test |  |
| `heating_pump_speed` | HR 7304 | Test |  |
| `heating_valve_position` | IR 7706 | Reported |  |
| `heating_stop_outdoor_temp` | HR 38 | Verified |  |
| `heating_cutoff_excess` | HR 7710 | Measured |  |
| `heating_cutoff_delay` | HR 7712 | Measured |  |
| `heat_curve_type` | HR 7702 | Verified |  |
| `heat_curve_slope` | HR 7701 | Verified | 0.1-4.0 |
| `heating_offset` | HR 7705 | Verified |  |
| `heat_curve_supply_min` | HR 7706 | Verified | 20-55 °C |
| `heat_curve_supply_max` | HR 7707 | Verified | 20-55 °C |
| `heating_regulator_p_gain` | HR 7708 | Verified |  |
| `heating_regulator_i_time` | HR 7709 | Verified |  |
| `return_limiter_mode` | HR 7713 | Test |  |
| `return_limiter_min_temp` | HR 7714 | Test |  |
| `return_limiter_max_temp` | HR 7716 | Verified | 30-85 °C |
| `return_limiter_max_gain` | HR 7717 | Verified |  |
| `return_limiter_priority` | HR 7718 | Reported | off/on |
| `heating_inlet_sensor_failure` | DI 7701 | Measured |  |
| `heating_exchanger_primary_return_sensor_failure` | DI 7702 | Measured |  |
| `outdoor_sensor_failure` | DI 7703 | Verified |  |
| `heating_motor_failure` | DI 7704 | Measured |  |
| `heating_high_temp_cutoff` | DI 7705 | Verified |  |
| `heating_inlet_frost_protection` | DI 7706 | Measured |  |
| `heating_pressure_critically_low` | DI 7308 | Verified |  |
| `thermistor_t1_temp` | IR 12801 | Measured |  |
| `thermistor_t2_temp` | IR 12802 | Verified |  |
| `thermistor_t3_temp` | IR 12803 | Verified |  |
| `thermistor_t4_temp` | IR 12804 | Verified |  |
| `thermistor_t5_temp` | IR 12805 | Verified |  |
| `thermistor_t6_temp` | IR 12806 | Verified |  |
| `thermistor_t7_temp` | IR 12807 | Measured |  |

## Faults the unit shows

The display's codes (installer guide for the Calefa II V). Code 28 is on DI 7703 (measured),
code 29 on DI 7705 (measured) and code 45 on DI 7308 (measured). The other alarm bits the library
reads, DI 6503-6517 and 7701-7706, have their names from the Sentio manual and the report; which
bit raises which code has not been seen on a unit yet.

IR 10670 holds the code the display shows, 0 while none shows (measured with code 45, three
times on 2026-12-20/21; read every address before, during and after). The full scan of firmware
2.12 ran while warning 45 showed, so it read DI 7308 on and IR 10670 at 45. The library names each
code below in `FaultCode`. While code 45 showed, IR 10668 and 10669 also went from 0 to 1 and
IR 10673 from 15 to 19, and back; their meaning is not known.

| Code | Name | Meaning |
|---|---|---|
| 1 | DHW_FAILURE | Hot water temperature sensor |
| 2 | DCW_FAILURE | Cold water temperature sensor |
| 3 | DHI_FAILURE | District heating inlet sensor |
| 4 | DHO_FAILURE | District heating return sensor |
| 5 | FLOW_FAILURE | Flow sensor |
| 6 | DHW_FAILURE | Hot water stepper motor or valve |
| 7 | DHW_MOTOR_STUCK | Hot water stepper motor stuck |
| 8 | DHI_FROST_PROTECT | The district heating inlet, its return or the hot water set off frost protection |
| 9 | LOW_ENERGY | Not enough energy to reach the hot water temperature |
| 21 | HS_FAILURE | Heating inlet sensor |
| 22 | CH_MOTOR_FAILURE | Heating stepper motor |
| 23 | CH_MOTOR_STUCK | Heating stepper motor stuck |
| 24 | PUMP_FEEDBACK | Heating pump gives no correct feedback |
| 25 | PUMP_ERROR | Heating pump reports a fault |
| 26 | HR_FAILURE | Heating return sensor |
| 27 | PRESSURE_FAILURE | Pressure sensor |
| 28 | OUT_FAILURE | Outdoor temperature sensor |
| 29 | HS_TOO_HIGH_HTCO | Heating inlet too high; the high-temperature cut-off has tripped |
| 30 | HS_FROST_PROTECT | The heating inlet set off frost protection |
| 45 | (none) | Heating circuit pressure critically low; the guide shows it on a screen, not in its list |

The guide lists codes 1-9 and 21-30; red ones are errors, yellow ones warnings. Codes 10-20 and
31-44 are not in it.

## Not yet known

- Which discrete inputs carry the display's other fault codes. Making a fault happen is not an
  option; a scan while a fault shows, or Wavin, can tell.
- What the discrete inputs 7304 and 7501-7512 mean: they are on, with no fault shown.
- Holding 10001-10190 and input 10017-10728: mostly zero, possibly statistics or energy counters.
- Whether the TCP port is fixed per unit.
- Writes over TCP: the room setpoint (HR 7501) and the maximum inlet temperature (HR 7707) are
  tested; no other register the library writes is.
- Which way round HR 6525 / 6526 are: the Sentio manual has them exclude hot water from vacation /
  standby, while the report names them vacation for hot water / allow standby. To settle it,
  change the setting on the display, read which way the register follows, and compare with what
  the display says the setting does.
- Whether HR 6527 is the boost pump mode, as the Sentio manual says, or the flow sensor type, as
  the report says, with the boost pump mode at HR 6531.
- Whether IR 10670 holds every code the display shows, warnings and errors alike: only 45 has been
  seen there.
- What IR 10668, 10669 and 10673 mean.
- What IR 7704 and HR 7304 hold: guessed to be the heating pump's demand and speed. They change with
  IR 7705, the pump itself, but the display shows only whether the pump is on. Capture's rule
  `input_7705` records what the unit's registers did each time the pump started or stopped.
