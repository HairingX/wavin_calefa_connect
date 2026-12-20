"""Using a Calefa: creating a client, and what a consumer reads of the unit itself."""
from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Iterable

from modbus_event_connect import CircuitBreaker, Client, ClientError, Clock, Exponential, Key, Level, Retry
from modbus_event_connect.modbus import ModbusConnection, ModbusDevice, ModbusTcpConnection

from ._model import CALEFA, FIRMWARE_RANGES, PointKey

DEFAULT_UNIT_ID = 1
"""The unit id a Calefa II answers on over Modbus TCP."""

_CONNECT_TIMEOUT = 3.0  # guess
_FRAME_GAP = 0.0  # guess
_TIMEOUT_MARGIN = 2.0  # guess
_RECONNECT = CircuitBreaker(
    after=3,  # guess
    retry=Retry(Exponential(2.0, factor=2.0, max=10.0), None),  # guess
)
_OFFLINE_AFTER_INTERVALS = 3  # guess: 30 s at FAST

PORTS = range(10000, 20000)
"""The ports a Calefa II has been found to serve Modbus TCP on."""
WAVIN_SERIAL_NUMBER_PREFIX = 1530
"""The serial number prefix a Wavin unit reports."""

_PROBE_CONNECT_TIMEOUT = 1.0  # guess: a unit on the local network accepts or refuses at once
_PROBE_TIMEOUT = 10.0  # guess: connecting and reading what is read once
_PROBES_AT_ONCE = 32  # guess


def create_client(*, host: str, port: int, unit_id: int = DEFAULT_UNIT_ID, level: Level = Level.DOCUMENTED,
                  read_only: bool = False, clock: Clock | None = None) -> Client:
    """A client for the Calefa at `host`, with its own connection; call `connect()` on it.

    The unit serves Modbus TCP on a port of its own, so `port` has no default. A unit that stops
    answering is asked again less and less often, and never given up on.

    Args:
        level: which points the unit has: those read on a Calefa II (VERIFIED), also those
            reported (DOCUMENTED), or every point, guesses included (TEST).
        read_only: refuse every write before it reaches the unit.
    """
    connection = ModbusTcpConnection(host, port, connect_timeout=_CONNECT_TIMEOUT, frame_gap=_FRAME_GAP,
                                     clock=clock)
    return _client(connection, unit_id, owns_connection=True, level=level, read_only=read_only, clock=clock)


def create_client_on(connection: ModbusConnection, *, unit_id: int = DEFAULT_UNIT_ID,
                     level: Level = Level.DOCUMENTED, read_only: bool = False, clock: Clock | None = None) -> Client:
    """A client on a connection the caller already owns.

    It behaves as one from `create_client`, except that its `disconnect()` leaves the connection
    open.
    """
    return _client(connection, unit_id, owns_connection=False, level=level, read_only=read_only, clock=clock)


def _client(connection: ModbusConnection, unit_id: int, *, owns_connection: bool, level: Level, read_only: bool,
            clock: Clock | None) -> Client:
    device = ModbusDevice(connection, unit_id, reconnect=_RECONNECT, models=(CALEFA,),
                          timeout_margin=_TIMEOUT_MARGIN, owns_connection=owns_connection, clock=clock)
    return Client(device, CALEFA, offline_after_intervals=_OFFLINE_AFTER_INTERVALS, level=level,
                  read_only=read_only, clock=clock)


def port_from_serial_number(number: int) -> int:
    """The port a unit with serial number `number` is expected to serve Modbus TCP on: 1 followed
    by the number's last four digits, as the unit this is known from does."""
    return PORTS.start + number % 10000


async def find_port(host: str, *, unit_id: int = DEFAULT_UNIT_ID, ports: Iterable[int] = PORTS,
                    connection: Callable[[str, int], ModbusConnection] | None = None) -> int | None:
    """The lowest of `ports` on which a Wavin unit answers at `host`, or None if it answers on none.

    Several ports are tried at once. On each that accepts a connection the unit's identity is
    read, read-only; nothing is written. A port that refuses or ignores the connection is passed
    over without a log entry.

    Args:
        connection: makes the connection to a port; a TCP connection by default.
    """
    make = connection or _probe_connection
    untried = iter(ports)
    found: list[int] = []

    async def probe() -> None:
        # Each probe takes the next port untried, so the ports are shared without a lock.
        for port in untried:
            if found:
                return
            if connection is None and not await _accepts_tcp(host, port):
                continue
            if await _answers_as_wavin(make(host, port), unit_id):
                found.append(port)

    async with asyncio.TaskGroup() as probes:
        for _ in range(_PROBES_AT_ONCE):
            probes.create_task(probe())
    return min(found, default=None)


async def _accepts_tcp(host: str, port: int) -> bool:
    # pymodbus logs a warning for every connection refused, and nearly every port of the search
    # refuses: only a port that accepts is handed to it.
    try:
        async with asyncio.timeout(_PROBE_CONNECT_TIMEOUT):
            _, writer = await asyncio.open_connection(host, port)
    except (OSError, TimeoutError):
        return False
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    return True


def _probe_connection(host: str, port: int) -> ModbusConnection:
    return ModbusTcpConnection(host, port, connect_timeout=_PROBE_CONNECT_TIMEOUT, frame_gap=_FRAME_GAP)


async def _answers_as_wavin(connection: ModbusConnection, unit_id: int) -> bool:
    client = _client(connection, unit_id, owns_connection=True, level=Level.DOCUMENTED, read_only=True,
                     clock=None)
    try:
        async with asyncio.timeout(_PROBE_TIMEOUT):
            await client.connect()
        return _value(client, PointKey.SERIAL_NUMBER_PREFIX) == WAVIN_SERIAL_NUMBER_PREFIX
    except (ClientError, TimeoutError):
        return False
    finally:
        await client.disconnect()


def firmware_version(client: Client) -> str | None:
    """The unit's firmware as it reports it, such as "2.12", from the values read during
    connect(); None if it reported none."""
    major, minor = _value(client, PointKey.SOFTWARE_MAJOR), _value(client, PointKey.SOFTWARE_MINOR)
    return f"{major}.{minor}" if major is not None and minor is not None else None


def firmware_known(client: Client) -> bool:
    """Whether the firmware the unit reported during connect() is one whose registers are known;
    on any other, only the registers every known firmware has are read."""
    major, minor = _value(client, PointKey.SOFTWARE_MAJOR), _value(client, PointKey.SOFTWARE_MINOR)
    return major is not None and minor is not None and (major, minor) in FIRMWARE_RANGES


def serial_number(client: Client) -> str | None:
    """The unit's serial number: its prefix and its number joined by a hyphen, such as
    "1530-12345678"; None if it reported either not."""
    prefix, number = _value(client, PointKey.SERIAL_NUMBER_PREFIX), _value(client, PointKey.SERIAL_NUMBER)
    return f"{prefix}-{number}" if prefix is not None and number is not None else None


def _value[T](client: Client, key: Key[T]) -> T | None:
    current = client.value(key)
    return current.value if current is not None else None
