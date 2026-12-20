"""Finding the port a unit serves Modbus TCP on, against simulated units behind simulated links."""
import asyncio
import logging
from collections.abc import Callable, Mapping

import pytest

from wavin_calefa_connect import (
    PORTS,
    WAVIN_SERIAL_NUMBER_PREFIX,
    ModbusConnection,
    find_port,
    port_from_serial_number,
)
from wavin_calefa_connect.testing import FunctionCode, SimulatedModbusGateway, simulated_unit

HOST = "192.0.2.10"
READS = {FunctionCode.READ_DISCRETE_INPUTS, FunctionCode.READ_HOLDING_REGISTERS,
         FunctionCode.READ_INPUT_REGISTERS}


class _SlowRefusal(SimulatedModbusGateway):
    """A port that refuses a connection after a moment, as one on a real network does."""

    def __init__(self) -> None:
        super().__init__({})
        self.link_down = True

    async def open(self) -> bool:
        await asyncio.sleep(0.001)
        return await super().open()


def _network(answering: Mapping[int, SimulatedModbusGateway],
             tried: list[int] | None = None, *, slow: bool = False) -> Callable[[str, int], ModbusConnection]:
    """A connection to each port: a unit's where one answers, otherwise one that is refused."""

    def connect(host: str, port: int) -> ModbusConnection:
        assert host == HOST
        if tried is not None:
            tried.append(port)
        if port in answering:
            return answering[port]
        if slow:
            return _SlowRefusal()
        refused = SimulatedModbusGateway({})
        refused.link_down = True
        return refused

    return connect


def _unit() -> SimulatedModbusGateway:
    return SimulatedModbusGateway({1: simulated_unit()})


async def test_the_port_a_unit_answers_on_is_found_among_every_port() -> None:
    assert await find_port(HOST, connection=_network({12821: _unit()})) == 12821


async def test_no_port_is_found_where_nothing_answers() -> None:
    assert await find_port(HOST, ports=range(10000, 10100), connection=_network({})) is None


async def test_the_lowest_port_a_unit_answers_on_is_given() -> None:
    found = await find_port(HOST, ports=range(10000, 10100), connection=_network({10050: _unit(), 10051: _unit()}))
    assert found == 10050


async def test_no_port_is_tried_once_a_unit_has_answered() -> None:
    tried: list[int] = []
    assert await find_port(HOST, connection=_network({10000: _unit()}, tried, slow=True)) == 10000
    assert len(tried) < 1000


async def test_a_modbus_device_that_is_not_wavins_is_passed_over() -> None:
    other = simulated_unit()
    other.input_registers[14] = WAVIN_SERIAL_NUMBER_PREFIX + 1
    stranger = SimulatedModbusGateway({1: other})
    found = await find_port(HOST, ports=range(10000, 10100),
                            connection=_network({10020: stranger, 10070: _unit()}))
    assert found == 10070


async def test_a_unit_on_another_unit_id_is_not_taken() -> None:
    elsewhere = SimulatedModbusGateway({2: simulated_unit()})
    assert await find_port(HOST, ports=[10000], connection=_network({10000: elsewhere})) is None
    assert await find_port(HOST, unit_id=2, ports=[10000], connection=_network({10000: elsewhere})) == 10000


async def test_the_search_only_reads() -> None:
    unit = simulated_unit()
    await find_port(HOST, ports=[10000], connection=_network({10000: SimulatedModbusGateway({1: unit})}))
    assert unit.requests
    assert {request.function for request in unit.requests} <= READS


async def test_a_port_that_accepts_but_never_answers_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("wavin_calefa_connect._calefa._PROBE_TIMEOUT", 0.05)
    silent = SimulatedModbusGateway({1: simulated_unit()}, delay=60.0)
    assert await asyncio.wait_for(
        find_port(HOST, ports=[10000], connection=_network({10000: silent})), timeout=5.0) is None


async def test_a_port_nothing_listens_on_is_refused_over_tcp() -> None:
    assert await find_port("127.0.0.1", ports=[1]) is None


async def test_a_refused_port_logs_no_warning(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    assert await find_port("127.0.0.1", ports=[1]) is None
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING] == []


async def test_a_port_that_accepts_but_is_no_modbus_device_is_passed_over_over_tcp(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("wavin_calefa_connect._calefa._PROBE_TIMEOUT", 0.5)

    async def hang_up(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.close()

    server = await asyncio.start_server(hang_up, "127.0.0.1", 0)
    async with server:
        port: int = server.sockets[0].getsockname()[1]
        assert await asyncio.wait_for(find_port("127.0.0.1", ports=[port]), timeout=5.0) is None


def test_the_expected_port_is_1_followed_by_the_serial_numbers_last_four_digits() -> None:
    assert port_from_serial_number(12345678) == 15678
    assert port_from_serial_number(10000) == 10000
    assert port_from_serial_number(9999) == 19999
    assert port_from_serial_number(87654321) in PORTS
