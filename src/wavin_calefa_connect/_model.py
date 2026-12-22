"""The Wavin Calefa II controller DHW-212 V ITC as a modbus_event_connect model: its registers,
the addresses each firmware has, how often each point is read, and how it is talked to."""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from enum import IntEnum
from types import MappingProxyType
from typing import Any

from modbus_event_connect import (
    Attempts,
    Certainty,
    DataType,
    Exponential,
    Key,
    Labels,
    Limits,
    Point,
    PollRate,
    RawAddress,
    Refresh,
    Retry,
    Scan,
    Section,
    Unit,
)
from modbus_event_connect.capture import CaptureRule, Changed, Equals, NotEquals
from modbus_event_connect.modbus import (
    DiscreteInput,
    HoldingRegister,
    InputRegister,
    ModbusModel,
    SingleWrite,
    plain,
)

_LOGGER = logging.getLogger(__name__)

type Table = type[DiscreteInput] | type[HoldingRegister] | type[InputRegister]
type Firmware = tuple[int, int]


def _ranges(*spans: tuple[int, int]) -> tuple[range, ...]:
    return tuple(range(first, last + 1) for first, last in spans)


FIRMWARE_RANGES: Mapping[Firmware, Mapping[Table, tuple[range, ...]]] = MappingProxyType({
    # A scan of every address of the three tables.
    (2, 12): MappingProxyType({
        DiscreteInput: _ranges((1, 5), (6503, 6517), (7301, 7302), (7304, 7310), (7501, 7512), (7701, 7706)),
        HoldingRegister: _ranges((3, 43), (50, 50), (6501, 6519), (6521, 6538), (7301, 7306), (7501, 7525),
                                 (7701, 7724), (10001, 10041), (10046, 10046), (10050, 10061), (10063, 10190)),
        InputRegister: _ranges((1, 2), (10, 27), (6502, 6515), (7301, 7310), (7501, 7511), (7701, 7724),
                               (10001, 10011), (10017, 10728), (12801, 12807),
                               *((12901 + 10 * n, 12904 + 10 * n) for n in range(7))),
    }),
    # A scan near the known blocks only: an address left out may be there too.
    (2, 6): MappingProxyType({
        DiscreteInput: _ranges((1, 5), (7701, 7706)),
        HoldingRegister: _ranges((3, 33), (35, 42), (50, 50), (6501, 6519), (6521, 6536), (7301, 7304),
                                 (7501, 7525), (7701, 7725), (10001, 10019)),
        InputRegister: _ranges((1, 2), (10, 24), (6502, 6515), (7301, 7309), (7501, 7511), (7701, 7707),
                               (10001, 10011), (10017, 10019)),
    }),
})
"""The addresses each firmware is known to have, by table. A read that touches one address the
unit does not have is refused as a whole, so only these are read."""


def known_addresses(firmware: Firmware | None) -> Mapping[Table, frozenset[int]]:
    """The addresses known for `firmware`: for a firmware not in `FIRMWARE_RANGES`, or none,
    those every known firmware has."""
    known = ([FIRMWARE_RANGES[firmware]] if firmware is not None and firmware in FIRMWARE_RANGES
             else list(FIRMWARE_RANGES.values()))
    found: dict[Table, frozenset[int]] = {}
    for table in (DiscreteInput, HoldingRegister, InputRegister):
        common: frozenset[int] | None = None
        for ranges in known:
            addresses = frozenset(address for numbers in ranges[table] for address in numbers)
            common = addresses if common is None else common & addresses
        found[table] = common or frozenset()
    return MappingProxyType(found)


# ======================================================================= value vocabularies


class DhwMode(IntEnum):
    """Values of the hot water mode register."""
    SCHEDULE = 0
    SCHEDULE_ADAPTIVE = 1
    ECO = 2
    """Circulation and hot bypass are off."""
    COMFORT = 3
    """Circulation and hot bypass are on."""


class CirculationState(IntEnum):
    """Values of the hot water circulation state register."""
    NONE = 0
    """Circulation is disabled."""
    IDLE = 1
    ON = 2


class BoostPumpMode(IntEnum):
    """Values of the hot water boost pump mode register."""
    OFF = 0
    LOW = 1
    HIGH = 2


class ModbusMode(IntEnum):
    """Values of the Modbus mode register."""
    DISABLED = 0
    READ_ONLY = 1
    READ_WRITE = 2
    WRITE_WITH_PASSWORD = 3


class HeatCurveType(IntEnum):
    """Values of the heat curve type register, as the Sentio manual numbers them. Of these, 0 and 2
    have been read on a Calefa II while its display showed that type."""
    MANUAL = 0
    CALCULATED = 1
    UNDERFLOOR = 2
    RADIATORS = 3


class BlockingSource(IntEnum):
    """What blocks the heating, as the Sentio manual numbers it.

    On a Calefa II, 0 has been read while nothing blocked, 9 while the display said the
    high-temperature cut-off blocked, and 4 while hot water ran for a long time. The unit may give
    codes not listed here. A name never changes: applications show and match it.
    """
    NONE = 0
    UNKNOWN_SOURCE = 1
    """The unit itself does not know the source."""
    CONTACT = 2
    FLOOR_TEMP = 3
    LOW_ENERGY = 4
    AIR_TEMP = 5
    DEW_POINT = 6
    OUTDOOR_TEMP = 7
    FAULT = 8
    HIGH_TEMP_CUTOFF = 9
    PERIODIC_ACTIVATION = 10
    BMS = 11
    DEADBAND = 12
    DRYING = 13
    HEATING_COOLING_MODE = 14
    INSUFFICIENT_DEMAND = 15
    COOLDOWN_PERIOD = 16
    SOURCE_NOT_RELEASED = 17
    ROOM_MODE = 18
    SYSTEM_INITIALIZING = 19
    SYSTEM_SHUTTING_DOWN = 20
    NO_OUTPUT = 21
    FIRST_OPEN_ACTIVATION = 22
    ROOM_WITHOUT_TEMP_SOURCE = 23
    ELEMENTS_BLOCKED = 24


class FaultCode(IntEnum):
    """The codes the display shows for a fault, which the active fault code register holds.

    Named for what is wrong. The codes and their meanings are those of Wavin's installer guide
    for the Calefa II V; 45 is the display's warning "pressure critically low", which the guide
    shows on a screen but does not list. The guide gives each a red (error) or yellow (warning)
    light. The unit may show codes not listed here. A name never changes: applications show and
    match it.
    """
    NONE = 0
    """No fault shows."""
    HOT_WATER_SENSOR_FAILURE = 1
    """Red: the hot water temperature sensor failed (DHW_FAILURE)."""
    COLD_WATER_SENSOR_FAILURE = 2
    """Red: the cold water temperature sensor failed (DCW_FAILURE)."""
    DISTRICT_HEATING_INLET_SENSOR_FAILURE = 3
    """Red: the district heating inlet sensor failed (DHI_FAILURE)."""
    DISTRICT_HEATING_RETURN_SENSOR_FAILURE = 4
    """Red: the district heating return sensor failed (DHO_FAILURE)."""
    FLOW_SENSOR_FAILURE = 5
    """Red: the flow sensor failed (FLOW_FAILURE)."""
    HOT_WATER_MOTOR_FAILURE = 6
    """Red: the hot water stepper motor or valve failed: a break, a short circuit or lasting
    overheating (DHW_FAILURE)."""
    HOT_WATER_MOTOR_STUCK = 7
    """Red: the hot water stepper motor is stuck (DHW_MOTOR_STUCK)."""
    DISTRICT_HEATING_FROST_PROTECTION = 8
    """Yellow: the district heating inlet, its return or the hot water set off frost protection;
    a small flow runs to keep the unit from freezing (DHI_FROST_PROTECT)."""
    LOW_ENERGY = 9
    """Yellow: not enough energy to reach the hot water temperature (LOW_ENERGY)."""
    HEATING_INLET_SENSOR_FAILURE = 21
    """Red: the heating inlet temperature sensor failed (HS_FAILURE)."""
    HEATING_MOTOR_FAILURE = 22
    """Red: the heating stepper motor failed (CH_MOTOR_FAILURE)."""
    HEATING_MOTOR_STUCK = 23
    """Red: the heating stepper motor is stuck (CH_MOTOR_STUCK)."""
    HEATING_PUMP_NO_FEEDBACK = 24
    """Red: the heating circulation pump gives no correct feedback signal (PUMP_FEEDBACK)."""
    HEATING_PUMP_FAILURE = 25
    """Red: the heating circulation pump reports a fault (PUMP_ERROR)."""
    HEATING_RETURN_SENSOR_FAILURE = 26
    """Yellow: the heating return temperature sensor failed (HR_FAILURE)."""
    PRESSURE_SENSOR_FAILURE = 27
    """Yellow: the pressure sensor failed (PRESSURE_FAILURE)."""
    OUTDOOR_SENSOR_FAILURE = 28
    """Yellow: the outdoor temperature sensor failed (OUT_FAILURE)."""
    HEATING_HIGH_TEMP_CUTOFF = 29
    """Yellow: the heating inlet got too hot and the high-temperature cut-off tripped
    (HS_TOO_HIGH_HTCO)."""
    HEATING_FROST_PROTECTION = 30
    """Yellow: the heating inlet set off frost protection; a small flow runs to keep the unit from
    freezing (HS_FROST_PROTECT)."""
    HEATING_PRESSURE_CRITICALLY_LOW = 45
    """The heating circuit's pressure is critically low: on at 0.7 bar, off at 0.8 bar, as read."""


# ==================================================================================== keys
#
# Every point has its key here, with the type of its value. The key strings never change.


def _members[K](namespace: type, kind: type[K]) -> tuple[K, ...]:
    return tuple(value for value in vars(namespace).values() if isinstance(value, kind))


class PointKey:
    """The key of each point of the unit."""
    # The location: the controller itself.
    DATAPOINT_MAJOR = Key("datapoint_major", int)
    DATAPOINT_MINOR = Key("datapoint_minor", int)
    DEVICE_TYPE = Key("device_type", int)
    HARDWARE_MAJOR = Key("hardware_major", int)
    SOFTWARE_MAJOR = Key("software_major", int)
    SOFTWARE_MINOR = Key("software_minor", int)
    SERIAL_NUMBER_PREFIX = Key("serial_number_prefix", int)
    SERIAL_NUMBER = Key("serial_number", int)
    OUTDOOR_TEMP = Key("outdoor_temp", float)
    OUTDOOR_TEMP_FILTERED = Key("outdoor_temp_filtered", float)
    OUTDOOR_TEMP_AVERAGED = Key("outdoor_temp_averaged", float)
    MODBUS_MODE = Key("modbus_mode", ModbusMode)
    LOCATION_NAME = Key("location_name", str)
    STANDBY_ENABLE = Key("standby_enable", bool)
    VACATION_ENABLE = Key("vacation_enable", bool)
    SYSTEM_WARNING = Key("system_warning", bool)
    SYSTEM_ERROR = Key("system_error", bool)
    ACTIVE_FAULT_CODE = Key("active_fault_code", int)
    """The code the display shows for the fault that shows, 0 for none; `FaultCode` names those
    known."""

    # Domestic hot water (DHW).
    DHW_STATE = Key("dhw_state", int)
    """The manual and a reading on a Calefa II disagree on what its values mean."""
    DHW_BLOCKING_SOURCE = Key("dhw_blocking_source", int)
    DHW_CIRCULATION_STATE = Key("dhw_circulation_state", CirculationState)
    DHW_TEMP = Key("dhw_temp", float)
    """The hot water leaving the unit (T4)."""
    DHW_SOURCE_INLET_TEMP = Key("dhw_source_inlet_temp", float)
    """The district heating inlet (T5)."""
    DHW_SOURCE_RETURN_TEMP = Key("dhw_source_return_temp", float)
    """The district heating return (T6)."""
    DHW_COLD_WATER_TEMP = Key("dhw_cold_water_temp", float)
    """The cold water coming in (T3); it warms up inside the unit while no water runs."""
    DHW_COLD_WATER_FLOW = Key("dhw_cold_water_flow", int)
    DHW_VALVE_POSITION = Key("dhw_valve_position", float)
    DHW_BOOST_PUMP_STATE = Key("dhw_boost_pump_state", int)
    DHW_REGULATOR_PHASE = Key("dhw_regulator_phase", int)
    DHW_MODE = Key("dhw_mode", DhwMode)
    DHW_ACCESS_LEVEL = Key("dhw_access_level", int)
    """The display's access level, user or installer."""
    DHW_BLOCK_REQUEST = Key("dhw_block_request", bool)
    """Whether heating and bypass are blocked."""
    DHW_TEMP_SET = Key("dhw_temp_set", float)
    DHW_TEMP_MIN = Key("dhw_temp_min", float)
    """The lowest hot water setpoint the display lets a user choose."""
    DHW_TEMP_MAX = Key("dhw_temp_max", float)
    """The highest hot water setpoint the display lets a user choose."""
    DHW_BYPASS_TEMP = Key("dhw_bypass_temp", float)
    DHW_CIRCULATION_PUMP_PRESENT = Key("dhw_circulation_pump_present", bool)
    DHW_CIRCULATION_INLET_TEMP = Key("dhw_circulation_inlet_temp", float)
    DHW_EXCLUDE_FROM_VACATION = Key("dhw_exclude_from_vacation", bool)
    DHW_EXCLUDE_FROM_STANDBY = Key("dhw_exclude_from_standby", bool)
    DHW_BOOST_PUMP_MODE = Key("dhw_boost_pump_mode", BoostPumpMode)
    DHW_LOW_ENERGY = Key("dhw_low_energy", bool)
    DHW_TEMP_HIGH = Key("dhw_temp_high", bool)
    DHW_MOTOR_FAILURE = Key("dhw_motor_failure", bool)
    DHW_SOURCE_INLET_SENSOR_FAILURE = Key("dhw_source_inlet_sensor_failure", bool)
    DHW_SOURCE_RETURN_SENSOR_FAILURE = Key("dhw_source_return_sensor_failure", bool)
    DHW_SENSOR_FAILURE = Key("dhw_sensor_failure", bool)
    DHW_COLD_WATER_SENSOR_FAILURE = Key("dhw_cold_water_sensor_failure", bool)
    DHW_PRESSURE_HIGH = Key("dhw_pressure_high", bool)
    DHW_PRESSURE_LOW = Key("dhw_pressure_low", bool)
    DHW_PRESSURE_CRITICAL_LOW = Key("dhw_pressure_critical_low", bool)
    DHW_NO_SECONDARY_PRESSURE = Key("dhw_no_secondary_pressure", bool)
    DHW_PRESSURE_SENSOR_FAILURE = Key("dhw_pressure_sensor_failure", bool)
    DHW_FLOW_SENSOR_FAILURE = Key("dhw_flow_sensor_failure", bool)
    DHW_SOURCE_INLET_FROST_PROTECTION = Key("dhw_source_inlet_frost_protection", bool)
    DHW_MOTOR_STUCK = Key("dhw_motor_stuck", bool)

    # The room temperature the heating aims for.
    ROOM_TEMP_SET = Key("room_temp_set", float)
    ROOM_TEMP_ECO = Key("room_temp_eco", float)
    ROOM_TEMP_COMFORT = Key("room_temp_comfort", float)
    ROOM_TEMP_EXTRA_COMFORT = Key("room_temp_extra_comfort", float)
    ROOM_TEMP_TARGET_ACTIVE = Key("room_temp_target_active", float)

    # The heating circuit.
    HEATING_ACTIVE = Key("heating_active", bool)
    HEATING_PRESSURE = Key("heating_pressure", float)
    HEATING_SUPPLY_TEMP = Key("heating_supply_temp", float)
    """The water sent to the heating (T2)."""
    HEATING_EXCHANGER_PRIMARY_RETURN_TEMP = Key("heating_exchanger_primary_return_temp", float)
    """The district heating side of the heating exchanger, on its way back (T1)."""
    HEATING_SUPPLY_TEMP_TARGET = Key("heating_supply_temp_target", float)
    """What the heat curve asks the inlet to be."""
    HEATING_BLOCKING_SOURCE = Key("heating_blocking_source", int)
    """What keeps the heating from running, 0 for nothing; `BlockingSource` names those known."""
    HEATING_PUMP_DEMAND = Key("heating_pump_demand", int)
    HEATING_PUMP_STATE = Key("heating_pump_state", int)
    HEATING_PUMP_SPEED = Key("heating_pump_speed", int)
    HEATING_VALVE_POSITION = Key("heating_valve_position", float)
    HEATING_STOP_OUTDOOR_TEMP = Key("heating_stop_outdoor_temp", float)
    """The heating stops while it is warmer than this outdoors."""
    HEATING_CUTOFF_EXCESS = Key("heating_cutoff_excess", float)
    """How far above the maximum inlet temperature the high-temperature cut-off starts to count."""
    HEATING_CUTOFF_DELAY = Key("heating_cutoff_delay", int)
    """The kelvin-seconds above that at which the high-temperature cut-off trips."""
    HEAT_CURVE_TYPE = Key("heat_curve_type", HeatCurveType)
    HEAT_CURVE_SLOPE = Key("heat_curve_slope", float)
    HEATING_OFFSET = Key("heating_offset", float)
    HEAT_CURVE_SUPPLY_MIN = Key("heat_curve_supply_min", float)
    HEAT_CURVE_SUPPLY_MAX = Key("heat_curve_supply_max", float)
    HEATING_REGULATOR_P_GAIN = Key("heating_regulator_p_gain", float)
    HEATING_REGULATOR_I_TIME = Key("heating_regulator_i_time", int)
    RETURN_LIMITER_MODE = Key("return_limiter_mode", int)
    RETURN_LIMITER_MIN_TEMP = Key("return_limiter_min_temp", float)
    RETURN_LIMITER_MAX_TEMP = Key("return_limiter_max_temp", float)
    RETURN_LIMITER_MAX_GAIN = Key("return_limiter_max_gain", float)
    RETURN_LIMITER_PRIORITY = Key("return_limiter_priority", bool)
    """Whether the return limit goes before the inlet temperature."""
    HEATING_INLET_SENSOR_FAILURE = Key("heating_inlet_sensor_failure", bool)
    """The sensor of the water sent to the heating (T2)."""
    HEATING_EXCHANGER_PRIMARY_RETURN_SENSOR_FAILURE = Key("heating_exchanger_primary_return_sensor_failure", bool)
    """The sensor of the heating exchanger's district heating return (T1)."""
    OUTDOOR_SENSOR_FAILURE = Key("outdoor_sensor_failure", bool)
    HEATING_MOTOR_FAILURE = Key("heating_motor_failure", bool)
    HEATING_HIGH_TEMP_CUTOFF = Key("heating_high_temp_cutoff", bool)
    """The high-temperature cut-off has tripped: the water sent to the heating got too hot."""
    HEATING_INLET_FROST_PROTECTION = Key("heating_inlet_frost_protection", bool)
    HEATING_PRESSURE_CRITICALLY_LOW = Key("heating_pressure_critically_low", bool)
    """The display's warning 45: the heating circuit's pressure is critically low."""

    # The thermistor inputs, as the controller board numbers them.
    THERMISTOR_T1_TEMP = Key("thermistor_t1_temp", float)
    THERMISTOR_T2_TEMP = Key("thermistor_t2_temp", float)
    THERMISTOR_T3_TEMP = Key("thermistor_t3_temp", float)
    THERMISTOR_T4_TEMP = Key("thermistor_t4_temp", float)
    THERMISTOR_T5_TEMP = Key("thermistor_t5_temp", float)
    THERMISTOR_T6_TEMP = Key("thermistor_t6_temp", float)
    THERMISTOR_T7_TEMP = Key("thermistor_t7_temp", float)
    """Not connected on a DHW-212 V ITC."""

    @classmethod
    def all(cls) -> tuple[Key[Any], ...]:
        """Every key, in the order declared."""
        kind: type[Key[Any]] = Key
        return _members(cls, kind)


UNITS = frozenset({Unit.CELSIUS, Unit.PERCENT, Unit.BAR, Unit.LITERS_PER_HOUR})
"""Every unit a Calefa value has."""

_ALARM_KIND = "alarm"
ALARM = Labels(kind=_ALARM_KIND)
"""Every alarm and warning bit, and the active fault code: what a change of the unit's warning or
error reads at once."""

ROOM_TARGET = "room_target"
"""The label group of the room target the heating aims for now, which a write of the room
setpoint or of a room preset can change."""

INLET_TARGET = "inlet_target"
"""The label group of the heating inlet target the heat curve gives, which a write of the minimum
or maximum inlet temperature can change."""


# ================================================================================ encodings
#
# Temperatures are signed hundredths, 0x7FFF being no reading; a register naming a state gives
# 0xFF for none, as in the Sentio manual's types.

_NO_READING = range(-0x8000, 0x7FFF)


def _number[T](key: Key[T], read: InputRegister | HoldingRegister, *, poll_rate: PollRate,
               certainty: Certainty, maximum: int = 0xFE, unit: Unit | None = None,
               write: HoldingRegister | None = None) -> Point[T]:
    """An unsigned number or a state, 0 to `maximum`; anything above is no value."""
    return Point(key, read=read, write=write, data_type=DataType.UINT16, valid_raw=range(0, maximum + 1),
                 poll_rate=poll_rate, unit=unit, certainty=certainty)


def _flag(key: Key[bool], read: InputRegister | HoldingRegister, *, poll_rate: PollRate,
          certainty: Certainty, write: HoldingRegister | None = None) -> Point[bool]:
    """0 off, 1 on; anything else is no value."""
    return Point(key, read=read, write=write, data_type=DataType.BOOL, valid_raw=range(0, 2), poll_rate=poll_rate,
                 certainty=certainty)


def _hundredths(key: Key[float], read: InputRegister | HoldingRegister, *, poll_rate: PollRate,
                certainty: Certainty, unit: Unit = Unit.CELSIUS, write: HoldingRegister | None = None,
                limits: Limits | None = None, on_write: Refresh | None = None,
                group: str | None = None) -> Point[float]:
    """Signed hundredths; 0x7FFF is no reading."""
    return Point(key, read=read, write=write, data_type=DataType.INT16, scale=0.01, valid_raw=_NO_READING,
                 poll_rate=poll_rate, unit=unit, limits=limits, on_write=on_write, certainty=certainty,
                 labels={"group": group} if group is not None else {})


def _tenths(key: Key[float], read: HoldingRegister, *, certainty: Certainty, write: HoldingRegister | None = None,
            limits: Limits | None = None) -> Point[float]:
    """Signed tenths; 0x7FFF is taken as no reading, as for hundredths."""
    return Point(key, read=read, write=write, data_type=DataType.INT16, scale=0.1, valid_raw=_NO_READING,
                 poll_rate=PollRate.SLOW, limits=limits, certainty=certainty)


def _alarm(key: Key[bool], read: DiscreteInput) -> Point[bool]:
    """An alarm bit: read rarely by itself, and at once whenever the unit's summary or what blocks
    its heating changes. It is verified once it has been read on while its fault showed."""
    return Point(key, read=read, data_type=DataType.BOOL, poll_rate=PollRate.RARE, labels={"kind": _ALARM_KIND},
                 certainty=Certainty.VERIFIED if key in _ALARMS_SEEN_ON else Certainty.REPORTED)


def _fault_code(key: Key[int], read: InputRegister) -> Point[int]:
    """The code of the fault that shows, 0-254; 255 is no value. Read at once when the unit's
    summary changes, as the alarm bits are, and often by itself, as one fault can follow another
    while the summary stays on."""
    return Point(key, read=read, data_type=DataType.UINT16, valid_raw=range(0, 0xFF), poll_rate=PollRate.MEDIUM,
                 labels={"kind": _ALARM_KIND}, certainty=Certainty.VERIFIED)


def _summary(key: Key[bool], read: DiscreteInput, *, certainty: Certainty) -> Point[bool]:
    """One of the unit's two aggregated alarm bits, kept current since its change sets off reading
    every alarm bit that is subscribed to."""
    return Point(key, read=read, data_type=DataType.BOOL, poll_rate=PollRate.FAST, poll_always=True,
                 on_change=Refresh(ALARM), certainty=certainty)


_ALARMS_SEEN_ON = frozenset({PointKey.OUTDOOR_SENSOR_FAILURE, PointKey.HEATING_HIGH_TEMP_CUTOFF,
                             PointKey.HEATING_PRESSURE_CRITICALLY_LOW})

_VERIFIED = Certainty.VERIFIED
_REPORTED = Certainty.REPORTED
_INFERRED = Certainty.INFERRED

# ================================================================================== points

LOCATION: list[Point[Any]] = [
    _number(PointKey.DATAPOINT_MAJOR, InputRegister(1), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    _number(PointKey.DATAPOINT_MINOR, InputRegister(2), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    _number(PointKey.DEVICE_TYPE, InputRegister(10), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    _number(PointKey.HARDWARE_MAJOR, InputRegister(11), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    _number(PointKey.SOFTWARE_MAJOR, InputRegister(12), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    _number(PointKey.SOFTWARE_MINOR, InputRegister(13), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    Point(PointKey.SERIAL_NUMBER_PREFIX, read=InputRegister(14), data_type=DataType.UINT16,
          valid_raw=range(0, 0xFFFF), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    Point(PointKey.SERIAL_NUMBER, read=InputRegister(15), data_type=DataType.UINT32,
          valid_raw=range(0, 0xFFFFFFFF), poll_rate=PollRate.STATIC, certainty=_VERIFIED),
    _hundredths(PointKey.OUTDOOR_TEMP, InputRegister(20), poll_rate=PollRate.MEDIUM, certainty=_VERIFIED),
    _hundredths(PointKey.OUTDOOR_TEMP_FILTERED, InputRegister(21), poll_rate=PollRate.MEDIUM, certainty=_REPORTED),
    _hundredths(PointKey.OUTDOOR_TEMP_AVERAGED, InputRegister(22), poll_rate=PollRate.MEDIUM, certainty=_REPORTED),
    _number(PointKey.MODBUS_MODE, HoldingRegister(6), poll_rate=PollRate.SLOW, certainty=_REPORTED),
    Point(PointKey.LOCATION_NAME, read=HoldingRegister(10), data_type=DataType.string(16), poll_rate=PollRate.STATIC,
          certainty=_VERIFIED),
    _flag(PointKey.STANDBY_ENABLE, HoldingRegister(26), write=HoldingRegister(26), poll_rate=PollRate.SLOW,
          certainty=_REPORTED),
    _flag(PointKey.VACATION_ENABLE, HoldingRegister(27), write=HoldingRegister(27), poll_rate=PollRate.SLOW,
          certainty=_REPORTED),
    _summary(PointKey.SYSTEM_WARNING, DiscreteInput(1), certainty=_VERIFIED),
    _summary(PointKey.SYSTEM_ERROR, DiscreteInput(2), certainty=_REPORTED),
    _fault_code(PointKey.ACTIVE_FAULT_CODE, InputRegister(10670)),
]

DHW: list[Point[Any]] = [
    _number(PointKey.DHW_STATE, InputRegister(6502), poll_rate=PollRate.FAST, certainty=_VERIFIED),
    _number(PointKey.DHW_BLOCKING_SOURCE, InputRegister(6503), poll_rate=PollRate.FAST, certainty=_REPORTED),
    _number(PointKey.DHW_CIRCULATION_STATE, InputRegister(6504), poll_rate=PollRate.FAST, certainty=_REPORTED),
    _hundredths(PointKey.DHW_TEMP, InputRegister(6505), poll_rate=PollRate.MEDIUM, certainty=_VERIFIED),
    _hundredths(PointKey.DHW_SOURCE_INLET_TEMP, InputRegister(6506), poll_rate=PollRate.MEDIUM, certainty=_VERIFIED),
    _hundredths(PointKey.DHW_SOURCE_RETURN_TEMP, InputRegister(6507), poll_rate=PollRate.MEDIUM,
                certainty=_VERIFIED),
    _hundredths(PointKey.DHW_COLD_WATER_TEMP, InputRegister(6509), poll_rate=PollRate.MEDIUM, certainty=_VERIFIED),
    Point(PointKey.DHW_COLD_WATER_FLOW, read=InputRegister(6510), data_type=DataType.UINT16,
          valid_raw=range(0, 0xFFFF), poll_rate=PollRate.FAST, unit=Unit.LITERS_PER_HOUR, certainty=_VERIFIED),
    _hundredths(PointKey.DHW_VALVE_POSITION, InputRegister(6511), poll_rate=PollRate.FAST, unit=Unit.PERCENT,
                certainty=_REPORTED),
    _number(PointKey.DHW_BOOST_PUMP_STATE, InputRegister(6512), poll_rate=PollRate.FAST, certainty=_INFERRED),
    _number(PointKey.DHW_REGULATOR_PHASE, InputRegister(6513), poll_rate=PollRate.FAST, certainty=_REPORTED),
    _number(PointKey.DHW_MODE, HoldingRegister(6517), write=HoldingRegister(6517), poll_rate=PollRate.SLOW,
            certainty=_REPORTED),
    _number(PointKey.DHW_ACCESS_LEVEL, HoldingRegister(6518), poll_rate=PollRate.SLOW, certainty=_VERIFIED),
    _flag(PointKey.DHW_BLOCK_REQUEST, HoldingRegister(6519), write=HoldingRegister(6519), poll_rate=PollRate.SLOW,
          certainty=_REPORTED),
    _hundredths(PointKey.DHW_TEMP_SET, HoldingRegister(6521), poll_rate=PollRate.SLOW, certainty=_VERIFIED),
    _hundredths(PointKey.DHW_TEMP_MIN, HoldingRegister(6534), poll_rate=PollRate.SLOW, certainty=_REPORTED),
    _hundredths(PointKey.DHW_TEMP_MAX, HoldingRegister(6535), poll_rate=PollRate.SLOW, certainty=_REPORTED),
    _hundredths(PointKey.DHW_BYPASS_TEMP, HoldingRegister(6522), poll_rate=PollRate.SLOW, certainty=_VERIFIED),
    _flag(PointKey.DHW_CIRCULATION_PUMP_PRESENT, HoldingRegister(6523), poll_rate=PollRate.SLOW,
          certainty=_REPORTED),
    _hundredths(PointKey.DHW_CIRCULATION_INLET_TEMP, HoldingRegister(6524), poll_rate=PollRate.SLOW,
                certainty=_REPORTED),
    # Not written: a report on the Calefa II names HR 6525 / 6526 the other way round.
    _flag(PointKey.DHW_EXCLUDE_FROM_VACATION, HoldingRegister(6525), poll_rate=PollRate.SLOW, certainty=_INFERRED),
    _flag(PointKey.DHW_EXCLUDE_FROM_STANDBY, HoldingRegister(6526), poll_rate=PollRate.SLOW, certainty=_INFERRED),
    # Not written: the Sentio manual names HR 6527 the boost pump mode, a report on the Calefa II its
    # flow sensor type.
    _number(PointKey.DHW_BOOST_PUMP_MODE, HoldingRegister(6527), poll_rate=PollRate.SLOW, certainty=_INFERRED),
    *(_alarm(key, DiscreteInput(address)) for address, key in enumerate((
        PointKey.DHW_LOW_ENERGY, PointKey.DHW_TEMP_HIGH, PointKey.DHW_MOTOR_FAILURE,
        PointKey.DHW_SOURCE_INLET_SENSOR_FAILURE, PointKey.DHW_SOURCE_RETURN_SENSOR_FAILURE,
        PointKey.DHW_SENSOR_FAILURE, PointKey.DHW_COLD_WATER_SENSOR_FAILURE, PointKey.DHW_PRESSURE_HIGH,
        PointKey.DHW_PRESSURE_LOW, PointKey.DHW_PRESSURE_CRITICAL_LOW, PointKey.DHW_NO_SECONDARY_PRESSURE,
        PointKey.DHW_PRESSURE_SENSOR_FAILURE, PointKey.DHW_FLOW_SENSOR_FAILURE,
        PointKey.DHW_SOURCE_INLET_FROST_PROTECTION, PointKey.DHW_MOTOR_STUCK,
    ), start=6503)),
]

ROOM_TEMP_LIMITS = Limits(10.0, 30.0)
"""The room temperatures the installer guide gives: 10-30 °C."""

HEAT_CURVE_SLOPE_LIMITS = Limits(0.1, 4.0, step=0.1)
"""The slopes the installer guide gives: 0.1-4.0."""

HEAT_CURVE_SUPPLY_LIMITS = Limits(20.0, 55.0)
"""The minimum and maximum inlet temperatures the installer guide gives for manual heating: its
"20/55 °C", read as the span of both. The minimum is not checked against the maximum: an
application that writes either must check it."""

RETURN_LIMITER_LIMITS = Limits(30.0, 85.0)
"""The return limiter temperatures the installer guide gives: 30-85 °C."""

ROOM: list[Point[Any]] = [
    _hundredths(PointKey.ROOM_TEMP_SET, HoldingRegister(7501), write=HoldingRegister(7501),
                limits=ROOM_TEMP_LIMITS, on_write=Refresh(Labels(group=ROOM_TARGET)),
                poll_rate=PollRate.SLOW, certainty=_VERIFIED),
    *(_hundredths(key, HoldingRegister(address), write=HoldingRegister(address), limits=ROOM_TEMP_LIMITS,
                  on_write=Refresh(Labels(group=ROOM_TARGET)), poll_rate=PollRate.SLOW, certainty=_VERIFIED)
      for address, key in enumerate((PointKey.ROOM_TEMP_ECO, PointKey.ROOM_TEMP_COMFORT,
                                     PointKey.ROOM_TEMP_EXTRA_COMFORT), start=7502)),
    _hundredths(PointKey.ROOM_TEMP_TARGET_ACTIVE, InputRegister(7510), poll_rate=PollRate.MEDIUM,
                certainty=_VERIFIED, group=ROOM_TARGET),
]

HEATING: list[Point[Any]] = [
    _flag(PointKey.HEATING_ACTIVE, InputRegister(7301), poll_rate=PollRate.FAST, certainty=_REPORTED),
    _hundredths(PointKey.HEATING_PRESSURE, InputRegister(7310), poll_rate=PollRate.MEDIUM, unit=Unit.BAR,
                certainty=_VERIFIED),
    _hundredths(PointKey.HEATING_SUPPLY_TEMP, InputRegister(7701), poll_rate=PollRate.MEDIUM, certainty=_VERIFIED),
    _hundredths(PointKey.HEATING_EXCHANGER_PRIMARY_RETURN_TEMP, InputRegister(7702), poll_rate=PollRate.MEDIUM,
                certainty=_REPORTED),
    _hundredths(PointKey.HEATING_SUPPLY_TEMP_TARGET, InputRegister(7703), poll_rate=PollRate.MEDIUM,
                certainty=_REPORTED, group=INLET_TARGET),
    # The alarm summary stays on while another warning shows; a cut-off then changes only this.
    Point(PointKey.HEATING_BLOCKING_SOURCE, read=InputRegister(7707), data_type=DataType.UINT16,
          valid_raw=range(0, 0xFF), poll_rate=PollRate.FAST, on_change=Refresh(ALARM), certainty=_REPORTED),
    _number(PointKey.HEATING_PUMP_DEMAND, InputRegister(7704), poll_rate=PollRate.FAST, certainty=_INFERRED),
    _number(PointKey.HEATING_PUMP_STATE, InputRegister(7705), poll_rate=PollRate.FAST, certainty=_INFERRED),
    _number(PointKey.HEATING_PUMP_SPEED, HoldingRegister(7304), poll_rate=PollRate.FAST, maximum=100,
            unit=Unit.PERCENT, certainty=_INFERRED),
    _hundredths(PointKey.HEATING_VALVE_POSITION, InputRegister(7706), poll_rate=PollRate.FAST, unit=Unit.PERCENT,
                certainty=_REPORTED),
    _hundredths(PointKey.HEATING_STOP_OUTDOOR_TEMP, HoldingRegister(38), poll_rate=PollRate.SLOW,
                certainty=_VERIFIED),
    _hundredths(PointKey.HEATING_CUTOFF_EXCESS, HoldingRegister(7710), poll_rate=PollRate.SLOW,
                certainty=_REPORTED),
    _number(PointKey.HEATING_CUTOFF_DELAY, HoldingRegister(7712), poll_rate=PollRate.SLOW,
            maximum=0xFFFE, certainty=_REPORTED),
    _number(PointKey.HEAT_CURVE_TYPE, HoldingRegister(7702), poll_rate=PollRate.SLOW, certainty=_VERIFIED),
    _tenths(PointKey.HEAT_CURVE_SLOPE, HoldingRegister(7701), write=HoldingRegister(7701),
            limits=HEAT_CURVE_SLOPE_LIMITS, certainty=_VERIFIED),
    _hundredths(PointKey.HEATING_OFFSET, HoldingRegister(7705), poll_rate=PollRate.SLOW, certainty=_VERIFIED),
    *(_hundredths(key, HoldingRegister(address), write=HoldingRegister(address), limits=HEAT_CURVE_SUPPLY_LIMITS,
                  on_write=Refresh(Labels(group=INLET_TARGET)), poll_rate=PollRate.SLOW, certainty=_VERIFIED)
      for address, key in ((7706, PointKey.HEAT_CURVE_SUPPLY_MIN), (7707, PointKey.HEAT_CURVE_SUPPLY_MAX))),
    _tenths(PointKey.HEATING_REGULATOR_P_GAIN, HoldingRegister(7708), certainty=_VERIFIED),
    _number(PointKey.HEATING_REGULATOR_I_TIME, HoldingRegister(7709), poll_rate=PollRate.SLOW,
            maximum=0xFFFE, certainty=_VERIFIED),
    _number(PointKey.RETURN_LIMITER_MODE, HoldingRegister(7713), poll_rate=PollRate.SLOW, certainty=_INFERRED),
    _hundredths(PointKey.RETURN_LIMITER_MIN_TEMP, HoldingRegister(7714), poll_rate=PollRate.SLOW,
                certainty=_INFERRED),
    _hundredths(PointKey.RETURN_LIMITER_MAX_TEMP, HoldingRegister(7716), write=HoldingRegister(7716),
                limits=RETURN_LIMITER_LIMITS, poll_rate=PollRate.SLOW, certainty=_VERIFIED),
    _tenths(PointKey.RETURN_LIMITER_MAX_GAIN, HoldingRegister(7717), certainty=_VERIFIED),
    _flag(PointKey.RETURN_LIMITER_PRIORITY, HoldingRegister(7718), write=HoldingRegister(7718),
          poll_rate=PollRate.SLOW, certainty=_REPORTED),
    *(_alarm(key, DiscreteInput(address)) for address, key in enumerate((
        PointKey.HEATING_INLET_SENSOR_FAILURE, PointKey.HEATING_EXCHANGER_PRIMARY_RETURN_SENSOR_FAILURE,
        PointKey.OUTDOOR_SENSOR_FAILURE, PointKey.HEATING_MOTOR_FAILURE, PointKey.HEATING_HIGH_TEMP_CUTOFF,
        PointKey.HEATING_INLET_FROST_PROTECTION,
    ), start=7701)),
    _alarm(PointKey.HEATING_PRESSURE_CRITICALLY_LOW, DiscreteInput(7308)),
]

THERMISTORS: list[Point[Any]] = [
    _hundredths(key, InputRegister(address), poll_rate=PollRate.MEDIUM,
                # T1 and T7 are not among the temperatures compared with the unit.
                certainty=_REPORTED if address in (12801, 12807) else _VERIFIED)
    for address, key in enumerate((
        PointKey.THERMISTOR_T1_TEMP, PointKey.THERMISTOR_T2_TEMP, PointKey.THERMISTOR_T3_TEMP,
        PointKey.THERMISTOR_T4_TEMP, PointKey.THERMISTOR_T5_TEMP, PointKey.THERMISTOR_T6_TEMP,
        PointKey.THERMISTOR_T7_TEMP,
    ), start=12801)
]

POINTS: Sequence[Point[Any]] = (*LOCATION, *DHW, *ROOM, *HEATING, *THERMISTORS)
"""Every point of the unit, whatever its firmware has."""

MAPPING_LIMIT = 65536
"""How far up its discrete inputs, holding registers and input registers a mapping of the unit
reads: every address Modbus has, 0-65535, as a firmware or model not known may hold a register
anywhere. Its points read no coil, which the unit refuses (exception 1), so none is mapped."""


# =========================================================================== capture rules

ALARM_RULE_NAMES: Mapping[Key[bool], str] = MappingProxyType({
    PointKey.DHW_LOW_ENERGY: "Low energy",
    PointKey.DHW_TEMP_HIGH: "Hot water temperature high",
    PointKey.DHW_MOTOR_FAILURE: "Hot water motor failure",
    PointKey.DHW_SOURCE_INLET_SENSOR_FAILURE: "District heating inlet sensor failure",
    PointKey.DHW_SOURCE_RETURN_SENSOR_FAILURE: "District heating return sensor failure",
    PointKey.DHW_SENSOR_FAILURE: "Hot water sensor failure",
    PointKey.DHW_COLD_WATER_SENSOR_FAILURE: "Cold water sensor failure",
    PointKey.DHW_PRESSURE_HIGH: "Pressure high",
    PointKey.DHW_PRESSURE_LOW: "Pressure low",
    PointKey.DHW_PRESSURE_CRITICAL_LOW: "Pressure critically low",
    PointKey.DHW_NO_SECONDARY_PRESSURE: "No secondary pressure",
    PointKey.DHW_PRESSURE_SENSOR_FAILURE: "Pressure sensor failure",
    PointKey.DHW_FLOW_SENSOR_FAILURE: "Flow sensor failure",
    PointKey.DHW_SOURCE_INLET_FROST_PROTECTION: "District heating inlet frost protection",
    PointKey.DHW_MOTOR_STUCK: "Hot water motor stuck",
    PointKey.HEATING_INLET_SENSOR_FAILURE: "Heating inlet sensor failure",
    PointKey.HEATING_EXCHANGER_PRIMARY_RETURN_SENSOR_FAILURE: "Heating exchanger primary return sensor failure",
    PointKey.OUTDOOR_SENSOR_FAILURE: "Outdoor sensor failure",
    PointKey.HEATING_MOTOR_FAILURE: "Heating motor failure",
    PointKey.HEATING_HIGH_TEMP_CUTOFF: "Heating high-temperature cut-off",
    PointKey.HEATING_INLET_FROST_PROTECTION: "Heating inlet frost protection",
    PointKey.HEATING_PRESSURE_CRITICALLY_LOW: "Heating pressure critically low",
})
"""The name of the capture rule of each alarm and warning bit, which is the bit's key."""

PUMP_STATUS = RawAddress("input", 7705)
"""The register the heating pump's state is guessed to be in. Its point is a guess, read only at
the Test level, so its rule reads the register itself, which every level can."""

CAPTURE_RULES: Sequence[CaptureRule] = (
    CaptureRule("fault_code", "Fault code shown", NotEquals(PointKey.ACTIVE_FAULT_CODE, 0)),
    *(CaptureRule(str(key), name, Equals(key, True)) for key, name in ALARM_RULE_NAMES.items()),
    CaptureRule("heating_pump", "Heating pump or demand changed",
                Changed(PointKey.HEATING_PUMP_STATE, PointKey.HEATING_PUMP_DEMAND, PointKey.HEATING_ACTIVE)),
    CaptureRule("input_7705", "Input register 7705 changed", Changed(PUMP_STATUS)),
)
"""When the unit is captured: a fault code shows, an alarm or warning bit comes on, the heating
pump or what it is asked for changes, or the register guessed to be the pump's state changes.
Provisional, as capture is."""


# ==================================================================================== scan


def within(point: Point[Any], known: Mapping[Table, frozenset[int]]) -> bool:
    """Whether every address `point` reads is among `known`."""
    read = point.read
    assert isinstance(read, (DiscreteInput, HoldingRegister, InputRegister))
    addresses = known[type(read)]
    return all(address in addresses for address in range(read.address, read.address + point.registers))


async def read_what_the_firmware_has(scan: Scan) -> None:
    """Remove every point at an address the unit's firmware is not known to have.

    The software version is read again at every scan check, so an update of the firmware scans
    the unit again.
    """
    found = await scan.read((PointKey.SOFTWARE_MAJOR, PointKey.SOFTWARE_MINOR))
    major, minor = found[PointKey.SOFTWARE_MAJOR].value, found[PointKey.SOFTWARE_MINOR].value
    firmware: Firmware | None = (major, minor) if isinstance(major, int) and isinstance(minor, int) else None
    if firmware not in FIRMWARE_RANGES:
        _LOGGER.warning("Calefa firmware %s is not one whose registers are known; only the registers every "
                        "known firmware has are read", "%d.%d" % firmware if firmware else "unknown")
    known = known_addresses(firmware)
    absent = [point.key for point in POINTS if not within(point, known)]
    if absent:
        scan.set_available(absent, False, reason="not known on this firmware")


_BUSY = Retry(
    Exponential(0.2, factor=2.0, max=None),  # guess
    Attempts(5),  # guess
)

CALEFA = ModbusModel(
    "Calefa II",
    "Wavin",
    [Section(LOCATION), Section(DHW), Section(ROOM), Section(HEATING), Section(THERMISTORS)],
    poll_intervals={
        PollRate.FAST: 10.0,  # guess
        PollRate.MEDIUM: 30.0,  # guess
        PollRate.SLOW: 60.0,  # guess
        PollRate.RARE: 900.0,  # guess
    },
    read_back_after=1.0,  # guess
    write_retry=_BUSY,
    scan_check=PollRate.RARE,
    identity_points=(),
    scan_steps=[read_what_the_firmware_has],
    numbering=plain(first_address=1),  # measured: the numbers are the addresses sent
    max_registers=125,  # measured: a full scan read 125 registers at a time
    max_bits=2000,  # measured: a full scan read 2000 discrete inputs at a time
    single_write=SingleWrite.FC06,  # reported
    bit_write=None,
    busy=_BUSY,
    answers_within=1.0,  # guess
    capture_rules=CAPTURE_RULES,
)
"""The Wavin Calefa II: its points, how often each is read, and how it is talked to over Modbus
TCP."""
