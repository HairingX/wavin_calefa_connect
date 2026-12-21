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
the room temperature has been written to a unit so far. The minimum inlet temperature is not
checked against the maximum: an application that writes either must check it, as the
[Home Assistant integration](https://github.com/HairingX/ha_wavin_calefa_connect) does.
`create_client(..., read_only=True)` refuses every write. `firmware_known(client)` says whether the firmware the unit reported is one of them.

A firmware or model whose registers are not known can be mapped: `await
client.map_areas(limit=MAPPING_LIMIT)` reads every address of the discrete inputs, holding
registers and input registers once, and gives the raw word of each the unit has. It writes nothing.

`wavin_calefa_connect.testing.simulated_unit()` gives a test a simulated Calefa II with the values
one gave.
