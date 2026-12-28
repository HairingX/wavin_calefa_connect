"""The Calefa model and client against a simulated Calefa II: what is read, on which firmware,
and what may be written."""
import asyncio
import inspect
import logging
import re
from pathlib import Path
from typing import Any

import pytest
from modbus_event_connect import Refresh
from modbus_event_connect.testing import assert_models_valid, resolve

from wavin_calefa_connect import (
    ALARM,
    CALEFA,
    FIRMWARE_RANGES,
    MAPPING_LIMIT,
    UNITS,
    Area,
    BlockingSource,
    BoostPumpMode,
    Certainty,
    CirculationState,
    Client,
    DataValue,
    DhwMode,
    FaultCode,
    HeatCurveType,
    InvalidValueError,
    Key,
    Labels,
    Level,
    ModbusMode,
    PointKey,
    PollRate,
    Quality,
    ReadOnlyError,
    Status,
    create_client,
    create_client_on,
    firmware_known,
    firmware_version,
    known_addresses,
    serial_number,
)
from wavin_calefa_connect._model import INLET_TARGET, POINTS, ROOM_TARGET, within
from wavin_calefa_connect.testing import (
    SERIAL_NUMBER,
    SERIAL_NUMBER_PREFIX,
    DiscreteInput,
    FakeClock,
    FunctionCode,
    HoldingRegister,
    InputRegister,
    SimulatedModbusDevice,
    SimulatedModbusGateway,
    simulated_unit,
)

REFERENCE = Path(__file__).parents[1] / "docs" / "calefa-modbus-reference.md"
TABLES = {"IR": InputRegister, "HR": HoldingRegister, "DI": DiscreteInput}
LEVELS = {"Verified": Certainty.VERIFIED, "Measured": Certainty.REPORTED, "Reported": Certainty.REPORTED,
          "Test": Certainty.INFERRED}


def _connected(unit: SimulatedModbusDevice | None = None, *, level: Level = Level.DOCUMENTED,
               read_only: bool = False) -> tuple[Client, SimulatedModbusDevice]:
    unit = unit or simulated_unit()
    client = create_client_on(SimulatedModbusGateway({1: unit}), level=level, read_only=read_only)
    asyncio.run(client.connect())
    return client, unit


def _value[T](client: Client, key: Key[T]) -> T | None:
    current = client.value(key)
    assert current is not None, key
    return current.value


def _addresses(unit: SimulatedModbusDevice, function: FunctionCode) -> dict[int, int]:
    return {FunctionCode.READ_DISCRETE_INPUTS: unit.discrete_inputs,
            FunctionCode.READ_HOLDING_REGISTERS: unit.holding_registers,
            FunctionCode.READ_INPUT_REGISTERS: unit.input_registers}[function]


def _every_read_is_of_addresses_the_unit_has(unit: SimulatedModbusDevice) -> None:
    for request in unit.requests:
        assert request.function is not FunctionCode.READ_COILS
        if request.function in (FunctionCode.READ_DISCRETE_INPUTS, FunctionCode.READ_HOLDING_REGISTERS,
                                FunctionCode.READ_INPUT_REGISTERS):
            has = _addresses(unit, request.function)
            assert all(a in has for a in range(request.address, request.address + request.count)), request


# ================================================================================== model

def test_the_model_is_valid() -> None:
    assert_models_valid([CALEFA], identities=[{}])


def test_every_key_is_one_point_and_every_point_has_a_key() -> None:
    keys = PointKey.all()
    assert len(set(keys)) == len(keys)
    assert set(keys) == set(resolve(CALEFA, {}, Level.TEST).points)


def test_the_key_strings_never_change() -> None:
    assert (PointKey.DHW_TEMP, PointKey.ROOM_TEMP_SET, PointKey.HEAT_CURVE_SLOPE, PointKey.THERMISTOR_T1_TEMP) == \
           ("dhw_temp", "room_temp_set", "heat_curve_slope", "thermistor_t1_temp")


def test_units_are_exactly_the_units_the_model_uses() -> None:
    points = resolve(CALEFA, {}, Level.TEST).points.values()
    assert UNITS == {point.unit for point in points if point.unit is not None}


def test_a_guess_is_read_only_at_the_test_level() -> None:
    guesses = {point.key for point in POINTS if point.certainty is Certainty.INFERRED}
    assert guesses
    documented, _ = _connected()
    assert not guesses & set(documented.points)
    test, _ = _connected(level=Level.TEST)
    assert guesses <= set(test.points)


@pytest.mark.parametrize(("level", "admitted"), [
    (Level.VERIFIED, {Certainty.VERIFIED}),
    (Level.DOCUMENTED, {Certainty.VERIFIED, Certainty.REPORTED}),
    (Level.TEST, set(Certainty)),
])
def test_each_level_reads_the_points_of_the_certainties_it_admits(level: Level, admitted: set[Certainty]) -> None:
    client, _ = _connected(level=level)
    assert set(client.points) == {point.key for point in POINTS if point.certainty in admitted}
    assert serial_number(client) and firmware_version(client) == "2.12"


@pytest.mark.parametrize(("certainty", "keys"), [
    (Certainty.VERIFIED, {PointKey.HEAT_CURVE_SUPPLY_MAX, PointKey.HEATING_OFFSET, PointKey.HEAT_CURVE_TYPE,
                          PointKey.HEATING_HIGH_TEMP_CUTOFF, PointKey.HEATING_PUMP_RUNNING}),
    (Certainty.REPORTED, {PointKey.HEATING_BLOCKING_SOURCE, PointKey.HEATING_CUTOFF_EXCESS,
                          PointKey.HEATING_MOTOR_FAILURE}),
    (Certainty.INFERRED, {PointKey.HEATING_PUMP_DEMAND, PointKey.HEATING_PUMP_SPEED,
                          PointKey.DHW_BOOST_PUMP_MODE}),
])
def test_a_point_is_as_certain_as_what_was_seen_on_a_unit(certainty: Certainty, keys: set[Key[Any]]) -> None:
    """Followed the display; read there and named by the manual; guessed, or named two ways."""
    assert {point.key for point in POINTS if point.key in keys and point.certainty is certainty} == keys


@pytest.mark.parametrize(("raw", "running"), [(0, False), (1, True), (255, None)])
def test_the_pump_runs_at_1_and_stands_at_0(raw: int, running: bool | None) -> None:
    """A display's PUM showed ON at 1, heating or merely pausing, and OFF at 0, stopped by the cut-off."""
    unit = simulated_unit()
    unit.input_registers[7705] = raw
    client, _ = _connected(unit, level=Level.VERIFIED)
    current = client.value(PointKey.HEATING_PUMP_RUNNING)
    assert current is not None and current.value is running


def test_every_point_is_at_an_address_the_newest_known_firmware_has() -> None:
    known = known_addresses((2, 12))
    assert [point.key for point in POINTS if not within(point, known)] == []


@pytest.mark.parametrize("text", [
    REFERENCE.read_text("utf-8"),
    REFERENCE.with_name("calefa-registers.csv").read_text("utf-8"),
    inspect.getsource(PointKey),
], ids=["reference", "registers", "keys"])
def test_the_inlet_the_district_heating_return_and_the_valve_opening_have_one_name(text: str) -> None:
    """Wavin's installer guide says fremløb, fjernvarme retur and ventilåbning; a key keeps its name."""
    assert re.findall(r"\b[Ss]upply\b|exchanger primary return \(T6\)|T6 hot water|valve position", text) == []


def test_the_reference_lists_every_register_the_library_reads_with_its_level() -> None:
    """The document changes with the code: a point, its register and its level, row by row."""
    section = REFERENCE.read_text("utf-8").split("## What the library reads", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `(\w+)` \| (IR|HR|DI) (\d+)(?:-(\d+))? \| (\w+) \| ([^|]*)\|$", section, re.MULTILINE)
    listed = {key: (TABLES[table], int(first), int(last or first), LEVELS[level], written.strip())
              for key, table, first, last, level, written in rows}
    assert len(listed) == len(rows)
    found: dict[str, tuple[Any, ...]] = {}
    for point in POINTS:
        assert point.read is not None
        _, _, _, _, written = listed.get(point.key, (None, None, None, None, ""))
        found[point.key] = (type(point.read), point.read.address, point.read.address + point.registers - 1,
                            point.certainty, written if point.writable else "")
    assert listed == found
    assert all(found[point.key][4] for point in POINTS if point.writable), "a register written without its range"


WRITTEN_NUMBERS: dict[Key[float], tuple[float, float]] = {
    PointKey.ROOM_TEMP_SET: (10.0, 30.0),
    PointKey.ROOM_TEMP_ECO: (10.0, 30.0),
    PointKey.ROOM_TEMP_COMFORT: (10.0, 30.0),
    PointKey.ROOM_TEMP_EXTRA_COMFORT: (10.0, 30.0),
    PointKey.HEAT_CURVE_SLOPE: (0.1, 4.0),
    PointKey.HEAT_CURVE_SUPPLY_MIN: (20.0, 55.0),
    PointKey.HEAT_CURVE_SUPPLY_MAX: (20.0, 55.0),
    PointKey.RETURN_LIMITER_MAX_TEMP: (30.0, 85.0),
}
"""The numbers written, each within the range Wavin's installer guide gives."""

WRITTEN_SWITCHES: dict[Key[bool], int] = {
    PointKey.STANDBY_ENABLE: 26,
    PointKey.VACATION_ENABLE: 27,
    PointKey.DHW_BLOCK_REQUEST: 6519,
    PointKey.RETURN_LIMITER_PRIORITY: 7718,
}
"""The on/off settings written, by the holding register each is written to: those the Sentio manual
or the report gives the values 0 and 1, and whose meaning no report contradicts."""


def test_only_the_settings_whose_values_are_documented_are_written() -> None:
    writable = {point.key for point in POINTS if point.writable}
    assert writable == {*WRITTEN_NUMBERS, *WRITTEN_SWITCHES, PointKey.DHW_MODE}


def test_every_point_is_written_to_the_register_it_is_read_from() -> None:
    for point in POINTS:
        if point.writable:
            assert point.write == point.read, point.key


@pytest.mark.parametrize(("key", "span"), WRITTEN_NUMBERS.items())
def test_a_number_is_written_within_the_guides_range(key: Key[float], span: tuple[float, float]) -> None:
    point = resolve(CALEFA, {}, Level.DOCUMENTED).points[key]
    found = point.write_range()
    assert found is not None and (found.min, found.max) == span


def test_a_change_of_the_alarm_summary_reads_the_alarms() -> None:
    points = resolve(CALEFA, {}, Level.DOCUMENTED).points
    for key in (PointKey.SYSTEM_WARNING, PointKey.SYSTEM_ERROR):
        point = points[key]
        assert point.poll_always and point.poll_rate is PollRate.FAST
        assert point.on_change is not None and point.on_change.targets == ALARM
    assert points[PointKey.DHW_FLOW_SENSOR_FAILURE].labels["kind"] == "alarm"


def test_a_change_of_what_blocks_the_heating_reads_the_alarms_while_the_summary_stays_on() -> None:
    """The simulated unit shows warning 45, so its summary is on before the cut-off trips."""
    def changed(key: Key[Any], old: DataValue[Any] | None, new: DataValue[Any]) -> None:
        pass

    async def run() -> None:
        unit, clock = simulated_unit(), FakeClock()
        client = create_client_on(SimulatedModbusGateway({1: unit}), clock=clock)
        await client.connect()
        keys: list[Key[Any]] = [PointKey.HEATING_BLOCKING_SOURCE, PointKey.HEATING_HIGH_TEMP_CUTOFF]
        for key in keys:
            client.subscribe(key, changed)
        await client.poll()
        assert _value(client, PointKey.HEATING_HIGH_TEMP_CUTOFF) is False
        unit.discrete_inputs[7705], unit.input_registers[7707] = 1, 9
        clock.advance(10)
        await client.poll()
        await client.poll()
        assert _value(client, PointKey.HEATING_BLOCKING_SOURCE) == BlockingSource.HIGH_TEMP_CUTOFF
        assert _value(client, PointKey.HEATING_HIGH_TEMP_CUTOFF) is True

    asyncio.run(run())


def test_every_alarm_bit_whose_meaning_is_known_is_read() -> None:
    alarms = {point.read.address for point in POINTS
              if isinstance(point.read, DiscreteInput) and point.labels.get("kind") == "alarm"}
    assert alarms == {*range(6503, 6518), *range(7701, 7707), 7308}


@pytest.mark.parametrize(("firmware", "address", "key"), [
    ((2, 12), 6513, PointKey.DHW_NO_SECONDARY_PRESSURE),
    ((2, 12), 6515, PointKey.DHW_FLOW_SENSOR_FAILURE),
    ((2, 12), 6517, PointKey.DHW_MOTOR_STUCK),
    ((2, 12), 7703, PointKey.OUTDOOR_SENSOR_FAILURE),
    ((2, 12), 7705, PointKey.HEATING_HIGH_TEMP_CUTOFF),
    ((2, 12), 7308, PointKey.HEATING_PRESSURE_CRITICALLY_LOW),
    ((2, 6), 7703, PointKey.OUTDOOR_SENSOR_FAILURE),
])
def test_an_alarm_bit_reads_as_its_own_fault_and_no_other(firmware: tuple[int, int], address: int,
                                                          key: Key[bool]) -> None:
    unit = simulated_unit(firmware)
    if 7308 in unit.discrete_inputs:
        unit.discrete_inputs[7308] = 0  # the simulated unit shows warning 45
    unit.discrete_inputs[address] = 1
    client, _ = _connected(unit)
    alarms = {point.key for point in POINTS if point.labels.get("kind") == "alarm"
              and isinstance(point.read, DiscreteInput) and point.key in client.points}
    assert {alarm for alarm in alarms if _value(client, alarm)} == {key}


def test_the_active_fault_code_is_the_displays_code_and_is_read_with_the_alarms() -> None:
    points = resolve(CALEFA, {}, Level.DOCUMENTED).points
    assert points[PointKey.ACTIVE_FAULT_CODE].labels["kind"] == "alarm"
    assert points[PointKey.ACTIVE_FAULT_CODE].poll_rate is PollRate.MEDIUM
    client, _ = _connected()
    assert _value(client, PointKey.ACTIVE_FAULT_CODE) == FaultCode.HEATING_PRESSURE_CRITICALLY_LOW == 45


@pytest.mark.parametrize(("raw", "code"), [(0, FaultCode.NONE), (29, FaultCode.HEATING_HIGH_TEMP_CUTOFF), (12, 12)])
def test_a_fault_code_reads_as_its_number_whether_or_not_it_is_named(raw: int, code: int) -> None:
    unit = simulated_unit()
    unit.input_registers[10670] = raw
    client, _ = _connected(unit)
    assert _value(client, PointKey.ACTIVE_FAULT_CODE) == code


def test_a_fault_code_of_255_has_no_value() -> None:
    unit = simulated_unit()
    unit.input_registers[10670] = 255
    client, _ = _connected(unit)
    current = client.value(PointKey.ACTIVE_FAULT_CODE)
    assert current is not None and (current.value, current.quality) == (None, Quality.NO_DATA)


def test_every_fault_code_has_its_own_name() -> None:
    assert len({code.name for code in FaultCode}) == len(FaultCode)
    assert [int(code) for code in FaultCode] == sorted(int(code) for code in FaultCode)


@pytest.mark.parametrize("key", [PointKey.ROOM_TEMP_SET, PointKey.ROOM_TEMP_ECO, PointKey.ROOM_TEMP_COMFORT,
                                 PointKey.ROOM_TEMP_EXTRA_COMFORT])
def test_a_new_room_temperature_rereads_the_target_the_heating_aims_for(key: Key[float]) -> None:
    points = resolve(CALEFA, {}, Level.DOCUMENTED).points
    assert points[key].on_write == Refresh(Labels(group=ROOM_TARGET))
    assert points[PointKey.ROOM_TEMP_TARGET_ACTIVE].labels["group"] == ROOM_TARGET


@pytest.mark.parametrize("key", [PointKey.HEAT_CURVE_SUPPLY_MIN, PointKey.HEAT_CURVE_SUPPLY_MAX])
def test_a_new_inlet_limit_rereads_the_inlet_target(key: Key[float]) -> None:
    points = resolve(CALEFA, {}, Level.DOCUMENTED).points
    assert points[key].on_write == Refresh(Labels(group=INLET_TARGET))
    grouped = {point.key for point in points.values() if point.labels.get("group") == INLET_TARGET}
    assert grouped == {PointKey.HEATING_SUPPLY_TEMP_TARGET}


def _ignore(*_: object) -> None:
    """A subscriber that only makes the client read its point."""


@pytest.mark.parametrize(("key", "value", "target", "register"), [
    (PointKey.HEAT_CURVE_SUPPLY_MIN, 30.0, PointKey.HEATING_SUPPLY_TEMP_TARGET, 7703),
    (PointKey.ROOM_TEMP_COMFORT, 21.0, PointKey.ROOM_TEMP_TARGET_ACTIVE, 7510),
])
def test_a_write_rereads_the_target_it_changes_a_moment_later(key: Key[float], value: float, target: Key[float],
                                                              register: int) -> None:
    """Without the refresh, the target is next read at its own rate, many seconds later."""
    unit = simulated_unit()
    clock = FakeClock()
    client = create_client_on(SimulatedModbusGateway({1: unit}), clock=clock)

    async def write() -> float | None:
        await client.connect()
        client.subscribe(target, _ignore)
        await client.poll()
        unit.input_registers[register] = 2100
        assert await client.write(key, value) is True
        clock.advance(CALEFA.timing.read_back_after)
        await client.poll()
        return _value(client, target)

    assert asyncio.run(write()) == 21.0


# ================================================================== firmware and addresses

def test_known_addresses_are_the_firmwares_own() -> None:
    known = known_addresses((2, 12))
    assert len(known[DiscreteInput]) == 47
    assert len(known[HoldingRegister]) == 316
    assert len(known[InputRegister]) == 837


def test_an_unknown_firmware_has_the_addresses_every_known_firmware_has() -> None:
    newest, oldest, unknown = known_addresses((2, 12)), known_addresses((2, 6)), known_addresses((9, 9))
    assert unknown == known_addresses(None)
    for table in (DiscreteInput, HoldingRegister, InputRegister):
        assert unknown[table] == newest[table] & oldest[table]


def test_the_simulated_unit_has_exactly_its_firmwares_addresses() -> None:
    unit = simulated_unit((2, 6))
    assert set(unit.input_registers) == known_addresses((2, 6))[InputRegister]
    assert (unit.input_registers[12], unit.input_registers[13]) == (2, 6)
    with pytest.raises(ValueError, match="2.7"):
        simulated_unit((2, 7))


def test_on_firmware_2_12_every_point_is_read() -> None:
    client, unit = _connected()
    assert set(client.points) == {point.key for point in POINTS if point.certainty is not Certainty.INFERRED}
    _every_read_is_of_addresses_the_unit_has(unit)


def test_on_firmware_2_6_only_what_it_has_is_read() -> None:
    client, unit = _connected(simulated_unit((2, 6)))
    assert PointKey.DHW_TEMP in client.points
    assert PointKey.THERMISTOR_T1_TEMP not in client.points
    assert PointKey.HEATING_PRESSURE not in client.points
    assert PointKey.DHW_LOW_ENERGY not in client.points
    _every_read_is_of_addresses_the_unit_has(unit)


def test_on_an_unknown_firmware_only_what_every_known_one_has_is_read(caplog: pytest.LogCaptureFixture) -> None:
    unit = simulated_unit()
    unit.input_registers[13] = 13
    with caplog.at_level(logging.WARNING):
        client, _ = _connected(unit)
    assert "2.13" in caplog.text
    assert not firmware_known(client)
    assert PointKey.THERMISTOR_T1_TEMP not in client.points
    assert PointKey.DHW_TEMP in client.points


@pytest.mark.parametrize("firmware", sorted(FIRMWARE_RANGES))
def test_each_firmware_whose_registers_are_known_is_known(firmware: tuple[int, int]) -> None:
    client, _ = _connected(simulated_unit(firmware))
    assert firmware_known(client)


def test_a_firmware_that_cannot_be_read_reads_what_every_known_one_has(caplog: pytest.LogCaptureFixture) -> None:
    unit = simulated_unit()
    unit.input_registers[12] = 0xFFFF
    with caplog.at_level(logging.WARNING):
        client, _ = _connected(unit)
    assert "unknown" in caplog.text
    assert firmware_version(client) is None
    assert not firmware_known(client)
    assert PointKey.THERMISTOR_T1_TEMP not in client.points


def test_the_coil_table_is_never_asked() -> None:
    _, unit = _connected()
    assert FunctionCode.READ_COILS not in unit.function_codes()


# ================================================================================ values

def test_temperatures_are_signed_hundredths_and_32767_is_no_reading() -> None:
    unit = simulated_unit()
    unit.input_registers[20] = 0x10000 - 250
    client, _ = _connected(unit)
    assert _value(client, PointKey.OUTDOOR_TEMP) == -2.5
    assert _value(client, PointKey.DHW_TEMP) == 46.7
    t7 = client.value(PointKey.THERMISTOR_T7_TEMP)
    assert t7 is not None and (t7.value, t7.quality) == (None, Quality.NO_DATA)


def test_the_values_a_calefa_ii_gave_read_as_their_meaning() -> None:
    client, _ = _connected(level=Level.TEST)
    assert _value(client, PointKey.LOCATION_NAME) == "Location"
    assert _value(client, PointKey.DHW_MODE) is DhwMode.ECO
    assert _value(client, PointKey.DHW_BOOST_PUMP_MODE) is BoostPumpMode.LOW
    assert _value(client, PointKey.DHW_CIRCULATION_STATE) is CirculationState.NONE
    assert _value(client, PointKey.MODBUS_MODE) is ModbusMode.READ_WRITE
    assert _value(client, PointKey.DHW_TEMP_SET) == 53.0
    assert _value(client, PointKey.DHW_EXCLUDE_FROM_VACATION) is True
    assert _value(client, PointKey.HEAT_CURVE_TYPE) is HeatCurveType.UNDERFLOOR
    assert _value(client, PointKey.HEAT_CURVE_SLOPE) == 0.6
    assert (_value(client, PointKey.DHW_TEMP_MIN), _value(client, PointKey.DHW_TEMP_MAX)) == (30.0, 60.0)
    assert _value(client, PointKey.HEATING_STOP_OUTDOOR_TEMP) == 19.0
    assert (_value(client, PointKey.HEATING_CUTOFF_EXCESS), _value(client, PointKey.HEATING_CUTOFF_DELAY)) == (
        5.0, 2500)
    assert _value(client, PointKey.HEATING_BLOCKING_SOURCE) == BlockingSource.NONE
    assert _value(client, PointKey.RETURN_LIMITER_MAX_GAIN) == -2.0
    assert _value(client, PointKey.HEATING_PRESSURE) == 0.7
    assert _value(client, PointKey.SYSTEM_WARNING) is True


def test_a_switch_answering_255_has_no_value() -> None:
    unit = simulated_unit()
    unit.holding_registers[27] = 255
    client, _ = _connected(unit)
    vacation = client.value(PointKey.VACATION_ENABLE)
    assert vacation is not None and (vacation.value, vacation.quality) == (None, Quality.NO_DATA)


def test_the_unit_says_its_firmware_and_serial_number() -> None:
    client, _ = _connected()
    assert firmware_version(client) == "2.12"
    assert serial_number(client) == f"{SERIAL_NUMBER_PREFIX}-{SERIAL_NUMBER}"


def test_no_serial_number_without_its_prefix() -> None:
    unit = simulated_unit()
    unit.input_registers[14] = 0xFFFF
    client, _ = _connected(unit)
    assert serial_number(client) is None


# ================================================================================ writes

def test_the_room_temperature_is_written_in_hundredths() -> None:
    client, unit = _connected()
    assert asyncio.run(client.write(PointKey.ROOM_TEMP_SET, 21.5)) is True
    assert unit.holding_registers[7501] == 2150


def test_the_slope_is_written_in_tenths() -> None:
    client, unit = _connected()
    assert asyncio.run(client.write(PointKey.HEAT_CURVE_SLOPE, 1.2)) is True
    assert unit.holding_registers[7701] == 12


@pytest.mark.parametrize(("key", "register", "value", "raw"), [
    (PointKey.ROOM_TEMP_ECO, 7502, 17.5, 1750),
    (PointKey.ROOM_TEMP_COMFORT, 7503, 21.0, 2100),
    (PointKey.ROOM_TEMP_EXTRA_COMFORT, 7504, 24.0, 2400),
    (PointKey.HEAT_CURVE_SUPPLY_MIN, 7706, 22.0, 2200),
    (PointKey.HEAT_CURVE_SUPPLY_MAX, 7707, 50.0, 5000),
    (PointKey.RETURN_LIMITER_MAX_TEMP, 7716, 42.5, 4250),
])
def test_a_temperature_setting_is_written_in_hundredths(key: Key[float], register: int, value: float,
                                                        raw: int) -> None:
    client, unit = _connected()
    assert asyncio.run(client.write(key, value)) is True
    assert unit.holding_registers[register] == raw


@pytest.mark.parametrize(("key", "register"), WRITTEN_SWITCHES.items())
def test_an_on_off_setting_is_written_as_1_and_0(key: Key[bool], register: int) -> None:
    client, unit = _connected()

    async def switch() -> list[int]:
        found: list[int] = []
        for on in (True, False):
            assert await client.write(key, on) is True
            found.append(unit.holding_registers[register])
        return found

    assert asyncio.run(switch()) == [1, 0]


def test_the_hot_water_mode_is_written_as_its_number() -> None:
    client, unit = _connected()
    assert asyncio.run(client.write(PointKey.DHW_MODE, DhwMode.COMFORT)) is True
    assert unit.holding_registers[6517] == 3
    assert _value(client, PointKey.DHW_MODE) is DhwMode.COMFORT


def test_only_the_hot_water_modes_the_manual_lists_can_be_written() -> None:
    point = resolve(CALEFA, {}, Level.DOCUMENTED).points[PointKey.DHW_MODE]
    assert point.codes is None
    assert point.states == (DhwMode.SCHEDULE, DhwMode.SCHEDULE_ADAPTIVE, DhwMode.ECO, DhwMode.COMFORT)


@pytest.mark.parametrize(("key", "span"), WRITTEN_NUMBERS.items())
def test_a_number_is_written_at_both_ends_of_the_guides_range(key: Key[float], span: tuple[float, float]) -> None:
    client, _ = _connected()

    async def write() -> list[float | None]:
        found: list[float | None] = []
        for value in span:
            assert await client.write(key, value) is True
            found.append(_value(client, key))
        return found

    assert asyncio.run(write()) == list(span)


@pytest.mark.parametrize(("key", "span"), WRITTEN_NUMBERS.items())
def test_a_value_just_outside_the_guides_range_is_refused(key: Key[float], span: tuple[float, float]) -> None:
    client, unit = _connected()
    point = resolve(CALEFA, {}, Level.DOCUMENTED).points[key]
    found = point.write_range()
    assert found is not None and found.step is not None
    before = dict(unit.holding_registers)
    for value in (round(span[0] - found.step, 2), round(span[1] + found.step, 2)):
        with pytest.raises(InvalidValueError):
            asyncio.run(client.write(key, value))
    assert unit.holding_registers == before


def test_a_hot_water_mode_the_manual_does_not_list_is_refused() -> None:
    client, unit = _connected()
    mode: Key[Any] = PointKey.DHW_MODE  # as a caller holding the key by its name has it
    with pytest.raises(InvalidValueError):
        asyncio.run(client.write(mode, 4))
    assert unit.holding_registers[6517] == 2


@pytest.mark.parametrize("key", [PointKey.DHW_TEMP_SET, PointKey.DHW_BYPASS_TEMP, PointKey.HEATING_OFFSET])
def test_a_setting_with_no_known_range_cannot_be_written(key: Key[float]) -> None:
    client, _ = _connected()
    assert not client.can_write(key)


@pytest.mark.parametrize("key", [PointKey.DHW_BOOST_PUMP_MODE, PointKey.DHW_EXCLUDE_FROM_VACATION,
                                 PointKey.DHW_EXCLUDE_FROM_STANDBY])
def test_a_setting_whose_register_has_two_meanings_is_not_written(key: Key[Any]) -> None:
    """The Sentio manual names HR 6527 the boost pump mode, a report on the Calefa II its flow sensor
    type; it names HR 6525 / 6526 the other way round."""
    client, _ = _connected(level=Level.TEST)
    assert client.has(key) and not client.can_write(key)


def test_a_read_only_client_refuses_every_write() -> None:
    client, unit = _connected(read_only=True)
    with pytest.raises(ReadOnlyError):
        asyncio.run(client.write(PointKey.ROOM_TEMP_SET, 21.0))
    assert unit.holding_registers[7501] == 2300


# ================================================================================ client

def test_a_client_of_its_own_is_made_for_the_units_port() -> None:
    client = create_client(host="192.0.2.10", port=12345)
    assert isinstance(client, Client)
    assert client.status(Status.CONNECTED).value is not True


def test_the_firmware_table_names_both_firmwares_read() -> None:
    assert set(FIRMWARE_RANGES) == {(2, 6), (2, 12)}


# ================================================================================= mapping


def test_a_mapping_reads_every_address_of_the_three_tables_the_unit_answers_and_no_coil() -> None:
    client, _ = _connected()
    assert set(client.mapping_areas(limit=MAPPING_LIMIT)) == {
        Area(space, 0, 65536) for space in ("discrete_input", "holding", "input")}


def test_a_full_mapping_finds_every_address_the_unit_has_and_nothing_else() -> None:
    client, unit = _connected()
    unit.requests.clear()
    found = asyncio.run(client.map_areas(limit=MAPPING_LIMIT))
    tables = {"discrete_input": unit.discrete_inputs, "holding": unit.holding_registers,
              "input": unit.input_registers}
    assert {(a.space, a.number) for a in found.values} == {
        (space, address) for space, table in tables.items() for address in table}
    assert all(found.values[a] == tables[a.space][a.number] for a in found.values)
    assert all(request.function is not FunctionCode.READ_COILS for request in unit.requests)
