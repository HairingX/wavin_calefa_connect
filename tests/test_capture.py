"""The Calefa's capture rules: what they read, that the model takes them, and that a simulated unit
is captured by them."""
from collections.abc import Mapping
from typing import Any, cast

import pytest
from modbus_event_connect.capture import SETTINGS_CHANGED, Changed, Equals, NotEquals
from modbus_event_connect.testing import assert_models_valid

from wavin_calefa_connect import (
    ALARM_RULE_NAMES,
    CALEFA,
    CAPTURE_RULES,
    PUMP_STATUS,
    Certainty,
    Client,
    Level,
    PointKey,
    RawAddress,
    create_client_on,
)
from wavin_calefa_connect import CaptureSettings
from wavin_calefa_connect._model import POINTS
from wavin_calefa_connect.testing import (
    FakeClock,
    InputRegister,
    SimulatedModbusDevice,
    SimulatedModbusGateway,
    simulated_unit,
)

MAP_LIMIT = 13_000
"""Numbers of each table mapped in these tests: past the highest address the unit has, 12967."""


def test_the_model_declares_its_capture_rules_and_takes_them() -> None:
    assert CALEFA.capture_rules == tuple(CAPTURE_RULES)
    assert_models_valid([CALEFA], identities=[{}])


def test_the_rule_keys_never_change() -> None:
    assert [rule.key for rule in CAPTURE_RULES] == [
        "fault_code",
        "dhw_low_energy", "dhw_temp_high", "dhw_motor_failure", "dhw_source_inlet_sensor_failure",
        "dhw_source_return_sensor_failure", "dhw_sensor_failure", "dhw_cold_water_sensor_failure",
        "dhw_pressure_high", "dhw_pressure_low", "dhw_pressure_critical_low", "dhw_no_secondary_pressure",
        "dhw_pressure_sensor_failure", "dhw_flow_sensor_failure", "dhw_source_inlet_frost_protection",
        "dhw_motor_stuck",
        "heating_inlet_sensor_failure", "heating_exchanger_primary_return_sensor_failure",
        "outdoor_sensor_failure", "heating_motor_failure", "heating_high_temp_cutoff",
        "heating_inlet_frost_protection", "heating_pressure_critically_low",
        "heating_pump", "input_7705",
    ]


def test_every_rule_has_a_name_and_the_default_follow_up() -> None:
    assert all(rule.name and rule.follow_up_s == 120 for rule in CAPTURE_RULES)
    assert len({rule.name for rule in CAPTURE_RULES}) == len(CAPTURE_RULES)


def test_a_fault_code_other_than_0_is_captured() -> None:
    [rule] = [rule for rule in CAPTURE_RULES if rule.key == "fault_code"]
    assert rule.condition == NotEquals(PointKey.ACTIVE_FAULT_CODE, 0)
    assert rule.name == "Fault code shown"


def test_every_alarm_and_warning_bit_has_a_rule_of_its_own_key_while_it_is_on() -> None:
    bits = [point.key for point in POINTS if point.labels.get("kind") == "alarm" and point.key.type is bool]
    assert bits and list(ALARM_RULE_NAMES) == bits
    rules = {rule.key: rule for rule in CAPTURE_RULES}
    for key in bits:
        assert rules[str(key)].condition == Equals(key, True)
        assert rules[str(key)].name == ALARM_RULE_NAMES[key]


def test_a_change_of_the_heating_pump_or_its_demand_is_captured() -> None:
    [rule] = [rule for rule in CAPTURE_RULES if rule.key == "heating_pump"]
    assert rule.condition == Changed(PointKey.HEATING_PUMP_STATE, PointKey.HEATING_PUMP_DEMAND,
                                     PointKey.HEATING_ACTIVE)
    assert rule.name == "Heating pump or demand changed"


def test_the_pump_status_register_is_read_raw_as_its_point_is_a_guess() -> None:
    [rule] = [rule for rule in CAPTURE_RULES if rule.key == "input_7705"]
    assert rule.condition == Changed(PUMP_STATUS) and PUMP_STATUS == RawAddress("input", 7705)
    [point] = [point for point in POINTS if point.read == InputRegister(7705)]
    assert point.key == PointKey.HEATING_PUMP_STATE and point.certainty is Certainty.INFERRED


# ============================================================================== capturing


def _quiet_unit() -> SimulatedModbusDevice:
    """A simulated unit showing no fault and no warning."""
    unit = simulated_unit()
    unit.input_registers[10670] = 0
    unit.discrete_inputs[1] = 0
    unit.discrete_inputs[7308] = 0
    return unit


async def _settle(client: Client, most: int = 1_000) -> None:
    """Poll while something is due now."""
    passes = 0
    while client.seconds_until_next_poll() == 0:
        await client.poll()
        passes += 1
        assert passes < most


def _summary(client: Client) -> dict[str, Any]:
    return cast(dict[str, Any], client.capture.summary()["summary"])


async def _connected(unit: SimulatedModbusDevice, level: Level) -> tuple[Client, FakeClock]:
    clock = FakeClock(autojump=True)
    client = create_client_on(SimulatedModbusGateway({1: unit}), level=level, clock=clock)
    await client.connect()
    return client, clock


_MAPPED: list[Mapping[str, object]] = []


async def _mapped() -> Mapping[str, object]:
    """An export holding the map of the simulated unit, made once: the map reads every gap one
    address at a time."""
    if not _MAPPED:
        client, _ = await _connected(_quiet_unit(), Level.DOCUMENTED)
        client.capture.start(CaptureSettings(map_limit=MAP_LIMIT))
        await _settle(client, 100_000)
        assert _summary(client)["map"]["state"] == "complete"
        _MAPPED.append(client.capture.export())
    return _MAPPED[0]


async def _capturing(unit: SimulatedModbusDevice, level: Level = Level.DOCUMENTED) -> tuple[Client, FakeClock]:
    """A client of `unit` with capture on, the unit mapped and its baseline read."""
    exported = await _mapped()
    client, clock = await _connected(unit, level)
    client.capture.load(exported)
    client.capture.start(CaptureSettings(map_limit=MAP_LIMIT))
    await _settle(client)
    summary = _summary(client)
    assert summary["map"]["state"] == "complete" and summary["baseline_at"] is not None
    return client, clock


async def _after(client: Client, clock: FakeClock, seconds: float) -> None:
    clock.advance(seconds)
    await _settle(client)


def _captures(client: Client, rule: str) -> list[dict[str, Any]]:
    captures = cast(dict[str, list[dict[str, Any]]], client.capture.export()["captures"])
    return captures.get(rule, [])


async def test_the_client_captures_by_the_models_rules_and_its_settings() -> None:
    client, _ = await _capturing(_quiet_unit())
    assert [rule.key for rule in client.capture.rules] == [*(rule.key for rule in CAPTURE_RULES), SETTINGS_CHANGED]


async def test_a_fault_code_that_shows_is_captured_with_what_changed() -> None:
    unit = _quiet_unit()
    client, clock = await _capturing(unit)
    unit.input_registers[10670] = 29
    unit.input_registers[10673] = 19
    await _after(client, clock, 30)
    [capture] = _captures(client, "fault_code")
    assert (capture["name"], capture["condition"]) == ("Fault code shown", "active_fault_code != 0")
    changes = {(change["space"], change["number"]): (change["old"], change["new"])
               for change in capture["start"]["changes"]}
    assert changes[("input", 10670)] == (0, 29)
    assert changes[("input", 10673)] == (0, 19)


async def test_a_warning_bit_that_comes_on_is_captured() -> None:
    unit = _quiet_unit()
    client, clock = await _capturing(unit)
    unit.discrete_inputs[1] = 1
    unit.discrete_inputs[7308] = 1
    await _after(client, clock, 10)
    [capture] = _captures(client, "heating_pressure_critically_low")
    assert capture["condition"] == "heating_pressure_critically_low == True"
    unit.discrete_inputs[1] = 0
    unit.discrete_inputs[7308] = 0
    await _after(client, clock, 10)
    [capture] = _captures(client, "heating_pressure_critically_low")
    assert capture["end"] is not None


@pytest.mark.parametrize("level", [Level.DOCUMENTED, Level.TEST])
async def test_a_change_of_the_pump_status_register_is_captured_at_every_level(level: Level) -> None:
    unit = _quiet_unit()
    client, clock = await _capturing(unit, level)
    unit.input_registers[7705] = 1
    await _after(client, clock, 10)
    [capture] = _captures(client, "input_7705")
    assert capture["changed"] == [{"key": "input 7705", "old": 0, "new": 1}]
    assert bool(_captures(client, "heating_pump")) is (level is Level.TEST)
