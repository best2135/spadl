"""NATS JetStream: the ``ACTIONS`` stream, message encoding, replay and consume (spec 003).

Messages follow ``docs/API.md`` §3: subject ``spadl.v1.match.<game_id>.action``, headers
``Nats-Msg-Id: <game_id>:<key>:<revision>`` and ``Spadl-Schema: v1``, JSON payload
``{key, provider, revision, action}`` with SPADL names instead of IDs.
"""

import asyncio
import contextlib
import dataclasses
import json
import logging
import math
import re
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable
from typing import Any

import nats
from nats.aio.client import Client
from nats.errors import ConnectionClosedError
from nats.js import JetStreamContext
from nats.js.api import DeliverPolicy, KeyValueConfig, StorageType, StreamConfig
from nats.js.errors import NotFoundError
from nats.js.kv import KeyValue

from .spadl import config
from .spadl.streaming import StreamedAction

logger = logging.getLogger(__name__)

DEFAULT_URL = "nats://localhost:4222"
STREAM = "ACTIONS"
INSIGHTS = "INSIGHTS"
MATCHES = "MATCHES"  # KV: match metadata, written by replay (spec 005)
MATCH_STATE = "MATCH_STATE"  # KV: match state, written by the match-state processor
SCHEMA = "v1"
DUPLICATE_WINDOW = 6 * 3600.0  # a match plus margin; the server default is 120 s
REVISION = 0  # corrections arrive in v0.6
_GAME_ID = re.compile(r"[A-Za-z0-9_-]+")
_NAMES = {"type": config.actiontypes, "result": config.results, "bodypart": config.bodyparts}
_COORDINATES = ("start_x", "start_y", "end_x", "end_y")


def subject(game_id: str | int) -> str:
    """The match's action subject; ``game_id`` must be a single NATS subject token."""
    if not _GAME_ID.fullmatch(str(game_id)):
        raise ValueError(f"game_id must match {_GAME_ID.pattern}, got {game_id!r}")
    return f"spadl.v1.match.{game_id}.action"


def encode(action: StreamedAction, provider: str) -> tuple[dict[str, str], bytes]:
    """Return the message headers and JSON payload for ``action``."""
    fields = dataclasses.asdict(action)
    key = fields.pop("key")
    for name, names in _NAMES.items():
        fields[name] = names[fields.pop(f"{name}_id")]
    for c in _COORDINATES:
        if math.isnan(fields[c]):
            fields[c] = None
    headers = {"Nats-Msg-Id": f"{action.game_id}:{key}:{REVISION}", "Spadl-Schema": SCHEMA}
    message = {"key": key, "provider": provider, "revision": REVISION, "action": fields}
    return headers, json.dumps(message).encode()


def decode(payload: bytes) -> StreamedAction:
    """Inverse of ``encode`` (the payload's provider and revision are dropped)."""
    message = json.loads(payload)
    fields = dict(message["action"])
    for name, names in _NAMES.items():
        fields[f"{name}_id"] = names.index(fields.pop(name))
    for c in _COORDINATES:
        if fields[c] is None:
            fields[c] = math.nan
    return StreamedAction(key=message["key"], **fields)


async def connect(url: str = DEFAULT_URL, timeout: float = 5.0) -> Client:
    """Connect to NATS, failing after ``timeout`` seconds (nats-py would retry forever)."""

    async def log_error(e: Exception) -> None:  # nats-py prints a traceback per failed attempt
        logger.debug("nats: %s", e)

    return await asyncio.wait_for(
        nats.connect(
            url,
            connect_timeout=max(1, int(timeout)),
            allow_reconnect=False,
            max_reconnect_attempts=0,
            error_cb=log_error,
        ),
        timeout,
    )


async def ensure_stream(js: JetStreamContext) -> None:
    """Create or update the ``ACTIONS`` stream (idempotent)."""
    await _ensure(js, STREAM, ["spadl.v1.match.*.action", "spadl.v1.match.*.correction"])


async def ensure_streams(js: JetStreamContext) -> None:
    """Create or update ``ACTIONS`` and ``INSIGHTS`` (idempotent)."""
    await ensure_stream(js)
    await _ensure(js, INSIGHTS, ["spadl.v1.match.*.xt", "spadl.v1.match.*.state"])


async def _ensure(js: JetStreamContext, name: str, subjects: list[str]) -> None:
    wanted = StreamConfig(
        name=name, subjects=subjects, storage=StorageType.FILE, duplicate_window=DUPLICATE_WINDOW
    )
    try:
        info = await js.stream_info(name)
    except NotFoundError:
        await js.add_stream(wanted)
        return
    if (info.config.subjects, info.config.duplicate_window) != (
        wanted.subjects,
        wanted.duplicate_window,
    ):
        await js.update_stream(wanted)


async def bucket(js: JetStreamContext, name: str) -> KeyValue:
    """Open a KV bucket, creating it if needed (idempotent)."""
    return await js.create_key_value(KeyValueConfig(bucket=name, storage=StorageType.FILE))


@dataclasses.dataclass
class ReplayResult:
    published: int = 0
    duplicates: int = 0
    skipped: int = 0


async def replay(
    js: JetStreamContext,
    actions: Iterable[StreamedAction],
    *,
    game_id: str,
    provider: str,
    speed: float | None = None,
    start: tuple[int, float] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
    metadata: dict[str, Any] | None = None,
) -> ReplayResult:
    """Publish ``actions`` in order, paced by match time.

    ``speed=None`` publishes as fast as possible. Waits use match-time gaps within a period
    divided by ``speed``; there is no wait across a period change. ``start=(period, seconds)``
    skips earlier actions. If the subject already holds messages, actions up to and including
    the last stored key are skipped (resume after a crash; spec 003, decision 2).
    ``metadata`` (spec 005) is written to the ``MATCHES`` KV bucket before any action.
    """
    await ensure_stream(js)
    if metadata is not None:
        matches = await bucket(js, MATCHES)
        await matches.put(str(game_id), json.dumps(metadata).encode())
    target = subject(game_id)
    resume_after = await _last_key(js, target)
    result = ReplayResult()
    started_at: float | None = None
    match_elapsed = 0.0
    prev: StreamedAction | None = None

    for action in actions:
        if resume_after is not None:
            result.skipped += 1
            if action.key == resume_after:
                resume_after = None
            continue
        if start is not None and (action.period_id, action.time_seconds) < start:
            result.skipped += 1
            continue
        if speed is not None:
            if started_at is None:
                started_at = clock()
            elif prev is not None and action.period_id == prev.period_id:
                match_elapsed += action.time_seconds - prev.time_seconds
            await sleep(max(0.0, started_at + match_elapsed / speed - clock()))
            prev = action
        headers, payload = encode(action, provider)
        ack = await js.publish(target, payload, headers=headers)
        if ack.duplicate:
            result.duplicates += 1
        else:
            result.published += 1

    if resume_after is not None:
        raise ValueError(
            f"{target} ends with {resume_after}, which this match doesn't contain; "
            "replay it under another --game-id"
        )
    return result


async def _last_key(js: JetStreamContext, target: str) -> str | None:
    try:
        message = await js.get_last_msg(STREAM, target)
    except NotFoundError:
        return None
    if not message.data:
        return None
    key: str = json.loads(message.data)["key"]
    return key


async def messages(
    js: JetStreamContext, game_id: str, from_start: bool
) -> AsyncGenerator[bytes, None]:
    """Yield the match's message payloads in order (an ordered, ephemeral consumer)."""
    policy = DeliverPolicy.ALL if from_start else DeliverPolicy.NEW
    sub = await js.subscribe(subject(game_id), ordered_consumer=True, deliver_policy=policy)
    try:
        async for message in sub.messages:
            yield message.data
    finally:
        with contextlib.suppress(ConnectionClosedError):  # e.g. closed on Ctrl-C
            await sub.unsubscribe()


__all__ = [
    "DEFAULT_URL",
    "INSIGHTS",
    "MATCHES",
    "MATCH_STATE",
    "Client",
    "ReplayResult",
    "bucket",
    "connect",
    "decode",
    "encode",
    "ensure_stream",
    "ensure_streams",
    "messages",
    "replay",
    "subject",
]
