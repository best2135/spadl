"""Shared fixtures for integration tests against a real NATS server (specs 003, 005).

Needs JetStream at ``$SPADLSTREAM_NATS`` (default ``nats://localhost:4222``, e.g.
``docker compose up -d``). Skips when unreachable, unless ``SPADLSTREAM_REQUIRE_NATS=1`` (CI).
"""

import asyncio
import os
import uuid
from pathlib import Path

import pytest
from kloppy import statsbomb
from kloppy.domain import EventDataset

from spadlstream import stream

from ..golden.test_golden import _download

URL = os.environ.get("SPADLSTREAM_NATS", stream.DEFAULT_URL)
MATCH = 7584


@pytest.fixture(scope="module", autouse=True)
def nats_server() -> None:
    async def probe() -> None:
        nc = await stream.connect(URL, timeout=2)
        await nc.close()

    try:
        asyncio.run(probe())
    except Exception as e:
        if os.environ.get("SPADLSTREAM_REQUIRE_NATS") == "1":
            raise
        pytest.skip(f"no NATS server at {URL}: {e!r}")


@pytest.fixture(scope="module")
def match() -> tuple[Path, Path, EventDataset]:
    events, lineups = _download("events", MATCH), _download("lineups", MATCH)
    with events.open("rb") as e, lineups.open("rb") as ln:
        return events, lineups, statsbomb.load(event_data=e, lineup_data=ln)


def new_game_id() -> str:
    return f"test-{uuid.uuid4().hex[:12]}"
