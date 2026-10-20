"""Replay and consume against a real NATS server (spec 003).

Needs JetStream at ``$SPADLSTREAM_NATS`` (default ``nats://localhost:4222``, e.g.
``docker compose up -d``). Skips when unreachable, unless ``SPADLSTREAM_REQUIRE_NATS=1`` (CI).
"""

import asyncio
import contextlib
import logging
import os
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest
from kloppy import statsbomb
from kloppy.domain import EventDataset

from spadlstream import cli, spadl, stream
from spadlstream.spadl import StreamedAction

from ..golden.test_golden import _download

pytestmark = [pytest.mark.nats, pytest.mark.golden]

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


async def stored(game_id: str) -> list[StreamedAction]:
    """All actions stored for ``game_id``, in stream order."""
    nc = await stream.connect(URL)
    js = nc.jetstream()
    info = await js.stream_info(stream.STREAM, subjects_filter=stream.subject(game_id))
    count = (info.state.subjects or {}).get(stream.subject(game_id), 0)
    out: list[StreamedAction] = []
    if count:
        async with contextlib.aclosing(stream.messages(js, game_id, from_start=True)) as payloads:
            async for payload in payloads:
                out.append(stream.decode(payload))
                if len(out) == count:
                    break
    await nc.close()
    return out


async def replay(game_id: str, actions: Iterator[StreamedAction]) -> stream.ReplayResult:
    nc = await stream.connect(URL)
    try:
        return await stream.replay(nc.jetstream(), actions, game_id=game_id, provider="statsbomb")
    finally:
        await nc.close()


def test_cli_replay_then_stream_equals_batch(
    match: tuple[Path, Path, EventDataset], caplog: pytest.LogCaptureFixture
) -> None:
    events, lineups, dataset = match
    game_id = new_game_id()
    argv = ["replay", "--provider", "statsbomb", "--events", str(events), "--lineups",
            str(lineups), "--game-id", game_id, "--nats", URL]  # fmt: skip
    started = time.perf_counter()
    assert cli.main(argv) == 0
    elapsed = time.perf_counter() - started

    actions = asyncio.run(stored(game_id))
    pd.testing.assert_frame_equal(
        spadl.to_frame(actions), spadl.from_kloppy(dataset, game_id=game_id)
    )
    print(f"\nreplay --speed max: {len(actions)} actions in {elapsed:.2f}s "
          f"({len(actions) / elapsed:,.0f} actions/s, incl. loading)")  # fmt: skip

    # Running it again on the complete match publishes nothing (decision 1).
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="spadlstream"):
        assert cli.main(argv) == 0
    assert "published=0" in caplog.text
    assert len(asyncio.run(stored(game_id))) == len(actions)


def test_crash_and_resume_without_duplicates(match: tuple[Path, Path, EventDataset]) -> None:
    _, _, dataset = match
    game_id = new_game_id()
    expected = list(spadl.stream_dataset(dataset, game_id=game_id))

    def crash_after(n: int) -> Iterator[StreamedAction]:
        for i, action in enumerate(spadl.stream_dataset(dataset, game_id=game_id)):
            if i == n:
                raise RuntimeError("simulated crash")
            yield action

    with pytest.raises(RuntimeError, match="simulated crash"):
        asyncio.run(replay(game_id, crash_after(700)))
    assert len(asyncio.run(stored(game_id))) == 700

    result = asyncio.run(replay(game_id, spadl.stream_dataset(dataset, game_id=game_id)))
    assert (result.published, result.skipped, result.duplicates) == (len(expected) - 700, 700, 0)
    assert asyncio.run(stored(game_id)) == expected


def test_cli_consume_from_start(match: tuple[Path, Path, EventDataset]) -> None:
    _, _, dataset = match
    game_id = new_game_id()
    first = list(spadl.stream_dataset(dataset, game_id=game_id))[:50]
    asyncio.run(replay(game_id, iter(first)))

    argv = [sys.executable, "-m", "spadlstream.cli", "consume", "--match", game_id,
            "--from-start", "--nats", URL]  # fmt: skip
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        assert proc.stdout is not None
        lines = [proc.stdout.readline() for _ in first]
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=10) == 0
    assert [stream.decode(line.encode()) for line in lines] == first
