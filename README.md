# wavin_calefa_connect

Event-driven, async Python client for the Wavin Calefa II district heating unit (controller
DHW-212 V ITC) over Modbus TCP on your own network: its sensors, settings and alarms, typed, and
told when a value changes. Built on `modbus_event_connect`.

Status: in development. What is known about the unit's registers: `docs/calefa-modbus-reference.md`.

## Connecting the unit

Put a network cable in the LAN port under the Calefa's display. The unit then serves Modbus TCP,
unit id 1, on a port of its own (not 502). Give the unit a fixed address in your router.
