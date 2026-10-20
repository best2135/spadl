"""Live xT and match state against a real NATS server (spec 005)."""

import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

import numpy as np
import pytest
from kloppy.domain import EventDataset, Ground

from spadlstream import processors, spadl, stream
from spadlstream.models import xt
from spadlstream.spadl import StreamedAction

from .conftest import URL, new_game_id

pytestmark = [pytest.mark.nats, pytest.mark.golden]


def expected(
    dataset: EventDataset, game_id: str
) -> tuple[list[StreamedAction], list[float | None], dict[str, Any]]:
    """Batch reference: actions, xT per action, and the final match state."""
    actions = list(spadl.stream_dataset(dataset, game_id=game_id))
    home = next(t.team_id for t in dataset.metadata.teams if t.ground == Ground.HOME)
    rates = xt.rate(
        xt.load(), spadl.play_left_to_right(spadl.from_kloppy(dataset, game_id=game_id), home)
    )
    values = [None if np.isnan(v) else float(v) for v in rates]
    meta = processors.match_metadata(dataset.metadata, game_id, "statsbomb")
    state = processors.initial_state(game_id, meta)
    for seq, (a, v) in enumerate(zip(actions, values, strict=True), start=1):
        state = processors.apply(state, a, seq, v, meta)
    return actions, values, state


async def run_processors(
    js: Any, game_id: str, until: Callable[[], Awaitable[bool]], durable_suffix: str = ""
) -> None:
    """Run both processors on one match until ``until()`` or 120 s."""
    procs = processors.Processors(js, xt.load())
    await procs.setup()
    stop = asyncio.Event()
    subject = stream.subject(game_id)
    xt_task = processors.consume(js, f"xt-{game_id}", procs.handle_xt, stop, subject)
    state_task = processors.consume(
        js, f"state-{game_id}", procs.handle_state, stop, subject, in_order=True
    )
    tasks = [asyncio.create_task(xt_task), asyncio.create_task(state_task)]
    deadline = time.monotonic() + 120
    while not await until() and time.monotonic() < deadline and not any(t.done() for t in tasks):
        await asyncio.sleep(0.2)
    stop.set()
    await asyncio.gather(*tasks)


async def state_of(js: Any, game_id: str) -> dict[str, Any] | None:
    kv = await stream.bucket(js, stream.MATCH_STATE)
    with contextlib.suppress(Exception):
        entry = await kv.get(game_id)
        return json.loads(entry.value) if entry.value else None
    return None


async def xt_messages(js: Any, game_id: str) -> list[dict[str, Any]]:
    subject = f"spadl.v1.match.{game_id}.xt"
    info = await js.stream_info(stream.INSIGHTS, subjects_filter=subject)
    count = (info.state.subjects or {}).get(subject, 0)
    out: list[dict[str, Any]] = []
    if count:
        sub = await js.subscribe(subject, ordered_consumer=True)
        while len(out) < count:
            out.append(json.loads((await sub.next_msg(timeout=5)).data))
        await sub.unsubscribe()
    return out


async def replay(js: Any, dataset: EventDataset, game_id: str) -> None:
    metadata = processors.match_metadata(dataset.metadata, game_id, "statsbomb")
    actions = spadl.stream_dataset(dataset, game_id=game_id)
    await stream.replay(js, actions, game_id=game_id, provider="statsbomb", metadata=metadata)


def without_seq(state: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k != "seq"}


def test_live_xt_and_match_state(match: tuple[Any, Any, EventDataset]) -> None:
    _, _, dataset = match
    game_id = new_game_id()
    actions, values, final = expected(dataset, game_id)

    async def main() -> None:
        nc = await stream.connect(URL)
        js = nc.jetstream()
        await replay(js, dataset, game_id)
        done = lambda: _done(js, game_id, len(actions))  # noqa: E731
        await run_processors(js, game_id, done)

        live = {m["key"]: m["xt"] for m in await xt_messages(js, game_id)}
        assert len(live) == len(actions)
        assert [live[a.key] for a in actions] == values  # exact, None <-> NaN

        state = await state_of(js, game_id)
        assert state is not None
        home, away = final["score"]  # dict order: home first
        assert state["score"] == {home: 3, away: 2}  # Belgium 3-2 Japan, official
        assert without_seq(state) == without_seq(final)
        await nc.close()

    asyncio.run(main())


async def _done(js: Any, game_id: str, n: int) -> bool:
    state = await state_of(js, game_id)
    if state is None or state["actions"] < n:
        return False
    subject = f"spadl.v1.match.{game_id}.xt"
    info = await js.stream_info(stream.INSIGHTS, subjects_filter=subject)
    return bool((info.state.subjects or {}).get(subject, 0) >= n)


class CrashAfter:
    """Proxy for a JetStreamContext whose N-th state snapshot publish 'crashes' the processor:
    the KV write has happened, the ack hasn't."""

    def __init__(self, js: Any, n: int, crashed: asyncio.Event) -> None:
        self._js, self._n, self._crashed = js, n, crashed

    def __getattr__(self, name: str) -> Any:
        return getattr(self._js, name)

    async def publish(self, subject: str, *args: Any, **kwargs: Any) -> Any:
        if subject.endswith(".state"):
            self._n -= 1
            if self._n == 0:
                self._crashed.set()
                raise RuntimeError("simulated crash after KV write, before ack")
        return await self._js.publish(subject, *args, **kwargs)


def test_state_survives_crash_between_write_and_ack(match: tuple[Any, Any, EventDataset]) -> None:
    _, _, dataset = match
    game_id = new_game_id()
    actions, _, final = expected(dataset, game_id)

    async def main() -> None:
        nc = await stream.connect(URL)
        js = nc.jetstream()
        await replay(js, dataset, game_id)
        crashed = asyncio.Event()

        async def until_crash() -> bool:
            return crashed.is_set()

        await run_processors(CrashAfter(js, 500, crashed), game_id, until_crash)
        partial = await state_of(js, game_id)
        assert partial is not None and partial["actions"] == 500  # written, not acked

        await run_processors(js, game_id, lambda: _done(js, game_id, len(actions)))
        state = await state_of(js, game_id)
        assert state is not None and without_seq(state) == without_seq(final)
        assert len(await xt_messages(js, game_id)) == len(actions)  # no duplicates
        await nc.close()

    asyncio.run(main())
