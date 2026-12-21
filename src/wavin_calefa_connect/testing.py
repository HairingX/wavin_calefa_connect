"""What a test of code that uses a Calefa needs: a simulated unit with the values a Calefa II
gave, behind a simulated connection, a clock the test moves, and what a request to it was."""
from collections.abc import Mapping
from types import MappingProxyType

from modbus_event_connect.modbus import (
    Coil,
    DiscreteInput,
    FunctionCode,
    HoldingRegister,
    InputRegister,
    Request,
)
from modbus_event_connect.testing import FakeClock, SimulatedModbusDevice, SimulatedModbusGateway

from ._model import FIRMWARE_RANGES, Firmware

__all__ = [
    "Coil",
    "DiscreteInput",
    "FakeClock",
    "FunctionCode",
    "HoldingRegister",
    "InputRegister",
    "Request",
    "SERIAL_NUMBER",
    "SERIAL_NUMBER_PREFIX",
    "SimulatedModbusDevice",
    "SimulatedModbusGateway",
    "simulated_unit",
]

SERIAL_NUMBER_PREFIX = 1530
"""The serial number prefix the simulated unit reports, as the Calefa II read did."""
SERIAL_NUMBER = 12345678
"""The serial number the simulated unit reports: an example, not a unit's."""

_DISCRETE_INPUTS: Mapping[int, int] = MappingProxyType({
    1: 1, 7304: 1, 7308: 1, **{address: 1 for address in range(7501, 7513)},
})
_HOLDING_REGISTERS: Mapping[int, int] = MappingProxyType({
    3: 1, 5: 19200, 6: 2, 8: 2, 10: 19567, 11: 25441, 12: 29801, 13: 28526, 30: 1, 32: 3600, 34: 1024,
    37: 1, 38: 1900, 39: 32767, 40: 500, 41: 300, 42: 300, 43: 32, 50: 1,
    6517: 2, 6521: 5300, 6522: 4000, 6524: 4500, 6525: 1, 6526: 1, 6527: 1, 6530: 88, 6532: 500, 6533: 1,
    6534: 3000, 6535: 6000, 6536: 300, 6537: 1,
    7305: 255, 7306: 10,
    7501: 2300, 7502: 1800, 7503: 2300, 7504: 2450, 7505: 1, 7506: 1600, 7507: 600, 7508: 1, 7512: 2300,
    7513: 2200, 7514: 4, 7515: 255, 7516: 32767, 7517: 32767, 7518: 1000, 7519: 3000,
    **{address: 32767 for address in range(7520, 7526)},
    7701: 6, 7702: 2, 7703: 6, 7704: 10, 7705: 200, 7706: 2500, 7707: 4500, 7708: 15, 7709: 20, 7710: 500,
    7712: 2500, 7713: 2, 7714: 4000, 7715: 20, 7716: 3900, 7717: 0x10000 - 20, 7719: 1, 7721: 10, 7723: 60,
    7724: 255,
})
_INPUT_REGISTERS: Mapping[int, int] = MappingProxyType({
    1: 1, 2: 1, 10: 3, 11: 8, 12: 2, 13: 12, 14: SERIAL_NUMBER_PREFIX,
    15: SERIAL_NUMBER >> 16, 16: SERIAL_NUMBER & 0xFFFF,
    19: 3960, 20: 481, 21: 479, 22: 479, 24: 3600, 27: 1440,
    6505: 4670, 6506: 4610, 6507: 3780, 6509: 3620, 6512: 3, 6514: 1025,
    7303: 3, 7305: 32767, 7306: 970, 7307: 255, 7308: 32767, 7309: 32767, 7310: 70,
    7501: 2, 7503: 2, 7505: 2, 7507: 32767, 7508: 32767, 7509: 32767, 7510: 2300, 7511: 2300,
    7701: 2990, 7702: 2590, 7703: 3932, 7704: 1, 10670: 45,
    12801: 2590, 12802: 3000, 12803: 3660, 12804: 4650, 12805: 4590, 12806: 3810, 12807: 32767,
})


def simulated_unit(firmware: Firmware = (2, 12)) -> SimulatedModbusDevice:
    """A Calefa II on `firmware`, one of those whose addresses are known: it has exactly those
    addresses, holds the values a Calefa II on firmware 2.12 gave, a serial number that is an
    example, and refuses the coil table, as the unit does.

    Raises:
        ValueError: the addresses of `firmware` are not known.
    """
    if firmware not in FIRMWARE_RANGES:
        raise ValueError(f"the addresses of firmware {firmware[0]}.{firmware[1]} are not known")
    ranges = FIRMWARE_RANGES[firmware]

    def image(table: type[DiscreteInput] | type[HoldingRegister] | type[InputRegister],
              values: Mapping[int, int]) -> dict[int, int]:
        return {address: values.get(address, 0) for numbers in ranges[table] for address in numbers}

    inputs = image(InputRegister, _INPUT_REGISTERS)
    inputs[12], inputs[13] = firmware
    return SimulatedModbusDevice(discrete_inputs=image(DiscreteInput, _DISCRETE_INPUTS),
                                 holding_registers=image(HoldingRegister, _HOLDING_REGISTERS),
                                 input_registers=inputs, max_registers=125, max_bits=2000,
                                 unsupported=(FunctionCode.READ_COILS,))
