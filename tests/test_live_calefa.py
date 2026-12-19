"""Read-only tests against a real Wavin Calefa II.

    Configure it either way:
        set CALEFA_HOST=<device-ip> and CALEFA_PORT=<port>   (environment variables)
        CALEFA_HOST = "<device-ip>"; CALEFA_PORT = <port>    (in mysecrets.py, which is gitignored)

    Optional:
        CALEFA_UNIT_ID   default 1

    Run:
        pytest tests/test_live_calefa.py -v -s

NOTHING HERE WRITES TO THE UNIT: the client is created read-only.
"""
from collections import Counter
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio

from conftest import live_or_skip, live_setting
from wavin_calefa_connect import (
    FIRMWARE_RANGES,
    Client,
    PointKey,
    Quality,
    ReadOnlyError,
    Unit,
    create_client,
    firmware_version,
)

HOST = live_setting("CALEFA_HOST")
PORT = live_setting("CALEFA_PORT")
UNIT_ID = int(live_setting("CALEFA_UNIT_ID") or "1")

pytestmark = [
    pytest.mark.asyncio(loop_scope="module"),
    *live_or_skip("Calefa II", CALEFA_HOST=HOST, CALEFA_PORT=PORT),
]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def live() -> AsyncGenerator[Client, None]:
    assert HOST is not None and PORT is not None   # guarded by the skip above
    client = create_client(host=HOST, port=int(PORT), unit_id=UNIT_ID, read_only=True)
    try:
        await client.connect()
    except Exception as err:
        pytest.fail(f"Could not connect to the unit at the configured host and port (unit id {UNIT_ID}): {err!r}")
    yield client
    await client.disconnect()


async def test_a_write_is_refused_before_it_reaches_the_unit(live: Client) -> None:
    """The guard itself must work, or every other test here would be a risk."""
    with pytest.raises(ReadOnlyError):
        await live.write(PointKey.ROOM_TEMP_SET, 20.0)


async def test_the_unit_is_a_calefa_ii_on_a_known_firmware(live: Client) -> None:
    version = firmware_version(live)
    print(f"\n  firmware {version}")
    device_type = live.value(PointKey.DEVICE_TYPE)
    assert device_type is not None and device_type.value == 3
    assert version in {f"{major}.{minor}" for major, minor in FIRMWARE_RANGES}


async def test_every_value_is_read(live: Client) -> None:
    """A read the unit refused would leave its points stale; after a clean connect none is."""
    qualities: Counter[str] = Counter()
    for key in live.points:
        current = live.value(key)
        if current is not None:
            qualities[current.quality.name] += 1
    print(f"\n  qualities over {len(live.points)} keys: {dict(qualities)}")
    assert qualities[Quality.STALE.name] == 0
    assert qualities[Quality.MISSING.name] == 0


async def test_every_temperature_decodes_as_a_temperature(live: Client) -> None:
    suspicious: list[tuple[str, object]] = []
    for key, point in live.points.items():
        current = live.value(key)
        if point.unit is Unit.CELSIUS and current is not None and current.quality is Quality.GOOD:
            if not isinstance(current.value, float) or not -50.0 <= current.value <= 130.0:
                suspicious.append((key, current.value))
    assert not suspicious, f"these did not decode as temperatures: {suspicious}"
