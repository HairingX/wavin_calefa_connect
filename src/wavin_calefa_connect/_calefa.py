"""Using a Calefa: creating a client, and what a consumer reads of the unit itself."""
from __future__ import annotations

from modbus_event_connect import CircuitBreaker, Client, Clock, Exponential, Key, Level, Retry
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
