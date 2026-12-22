# wavin_calefa_connect

Event-driven, async Python client for the Wavin Calefa II district heating unit (controller
DHW-212 V ITC) over Modbus TCP on your own network: its sensors, settings and alarms, typed, and
told when a value changes. Built on `modbus_event_connect`.

What is known about the unit's registers, how sure each value is, and which of them the library
reads: [the Modbus reference](https://github.com/HairingX/wavin_calefa_connect/blob/main/docs/calefa-modbus-reference.md).

## Connecting the unit

Put a network cable in the LAN port under the Calefa's display. The unit then serves Modbus TCP,
unit id 1, on a port of its own (not 502). Give the unit a fixed address in your router.

The port is not published. On the unit read so far it is 1 followed by the last four digits of
its serial number, such as 15678 for serial number 12345678: `port_from_serial_number(number)`.
`await find_port(host)` tries every port from 10000 to 19999 and gives the lowest on which a Wavin
unit answers, or None; it only reads the unit's identity.

## Use

```python
import asyncio

from wavin_calefa_connect import PointKey, create_client


async def main() -> None:
    client = create_client(host="192.0.2.10", port=12345)
    await client.connect()
    print(client.value(PointKey.DHW_TEMP))

    def changed(key, old, new):
        print(key, new.value)

    client.subscribe(PointKey.HEATING_SUPPLY_TEMP, changed)
    await client.run()


asyncio.run(main())
```

The client reads only the registers the unit's firmware is known to have: a read that touches one
address the unit does not have is refused as a whole. It writes only the settings whose values are
known: within the ranges of Wavin's installer guide, the room temperature and its eco, comfort and
extra comfort presets (10-30 °C), the heat curve slope (0.1-4.0), the minimum and maximum inlet
temperatures (20-55 °C) and the return limiter's maximum temperature (30-85 °C); with the values
of Wavin's Sentio Modbus manual, standby, vacation, the hot water mode and block request; and the
return limiter priority, from a report on the Calefa II and the Sentio manual's equivalent. Only
the room temperature and the maximum inlet temperature have been written to a unit so far. The minimum inlet temperature is not
checked against the maximum: an application that writes either must check it, as the
[Home Assistant integration](https://github.com/HairingX/ha_wavin_calefa_connect) does.
`create_client(..., read_only=True)` refuses every write. `firmware_known(client)` says whether the firmware the unit reported is one of them.

A firmware or model whose registers are not known can be mapped: `await
client.map_areas(limit=MAPPING_LIMIT)` reads every address of the discrete inputs, holding
registers and input registers once, and gives the raw word of each the unit has. It writes nothing.

## How certain a value is

Wavin publishes no register map for the Calefa II, so each point says how certain it is, and a
client is created at the level it is to read:

| `Level` | Reads |
|---|---|
| `VERIFIED` | only values seen to follow the unit: its display, a draw of water or a change of a setting |
| `DOCUMENTED`, the default | also values named by Wavin's Sentio manual or a report, not yet checked against the unit |
| `TEST` | also guesses, such as the heating pump's state, and registers the sources disagree on |

[docs/calefa-modbus-reference.md](https://github.com/HairingX/wavin_calefa_connect/blob/main/docs/calefa-modbus-reference.md) gives the level of every
register read, and what was seen.

## Capture

**Provisional**, as capture in `modbus_event_connect` is: its rules and data may change in any
release. A client's `capture` records what the unit's registers did when something happened; it
is off until started, and nothing of it runs while off. See
[capture in modbus_event_connect](https://github.com/HairingX/modbus_event_connect#capturing-what-a-unit-does)
for how it maps the unit, what a capture holds and how much is kept.

```python
from wavin_calefa_connect import CaptureSettings

client.capture.start(CaptureSettings(captures_per_rule=50, max_bytes=10_000_000))
...
data = client.capture.export()   # plain data for JSON
```

The Calefa's rules, `CAPTURE_RULES`, each with a stable key:

| Key | Captured when |
|---|---|
| `fault_code` | the display shows a fault code: `active_fault_code` is not 0 |
| each alarm and warning bit's key, such as `heating_pressure_critically_low` | the bit is on |
| `heating_pump` | the heating pump's state, its demand or "heating active" changes |
| `input_7705` | input register 7705 changes |

Input register 7705 is guessed to be the heating pump's state; its point `heating_pump_state`,
like `heating_pump_demand`, is read only at the Test level, so `heating_pump` sees them only there,
and `input_7705` reads the register itself at every level. The built-in rule `settings_changed`
captures any change of a setting.

`wavin_calefa_connect.testing.simulated_unit()` gives a test a simulated Calefa II with the values
one gave.
