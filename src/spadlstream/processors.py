"""xT and match-state processors (spec 005).

Both consume ``ACTIONS`` with durable pull consumers and explicit acks. The xT processor is
stateless (redelivery republishes the same ``Nats-Msg-Id``, which dedup drops). The match-state
processor stores the stream sequence of the last applied action in ``MATCH_STATE`` and writes
with compare-and-set, so each action is applied exactly once (NFR-2).
"""

import asyncio
import json
import logging
import math
from collections.abc import Awaitable, Callable
from typing import Any

from kloppy.domain import Ground, Metadata
from nats.aio.msg import Msg
from nats.js import JetStreamContext
from nats.js.api import AckPolicy, ConsumerConfig
from nats.js.errors import KeyNotFoundError
from nats.js.kv import KeyValue

from . import stream
from .models import xt
from .spadl import config
from .spadl.streaming import StreamedAction

logger = logging.getLogger(__name__)

SCHEMA = "v1"
ACTIONS_SUBJECT = "spadl.v1.match.*.action"
_SHOTS = {config.actiontypes.index(t) for t in ("shot", "shot_penalty", "shot_freekick")}
_SUCCESS = config.results.index("success")
_OWNGOAL = config.results.index("owngoal")
_MOVES = {config.actiontypes.index(t) for t in ("pass", "cross", "dribble")}  # as xt.rate
_LAST_REGULAR_PERIOD = 4  # period 5 is the penalty shoot-out


# --- rules (pure) ---------------------------------------------------------------------------


def match_metadata(metadata: Metadata, game_id: str | int, provider: str) -> dict[str, Any]:
    """The ``MATCHES`` value for a match, from kloppy metadata."""
    teams = [
        {
            "team_id": t.team_id,
            "name": t.name,
            "ground": "home" if t.ground == Ground.HOME else "away",
        }
        for t in metadata.teams
    ]
    home = next(t["team_id"] for t in teams if t["ground"] == "home")
    away = next(t["team_id"] for t in teams if t["ground"] == "away")
    return {
        "schema": SCHEMA,
        "game_id": str(game_id),
        "provider": provider,
        "home_team_id": home,
        "away_team_id": away,
        "teams": teams,
    }


def initial_state(game_id: str, meta: dict[str, Any]) -> dict[str, Any]:
    teams = (meta["home_team_id"], meta["away_team_id"])
    return {
        "schema": SCHEMA,
        "game_id": game_id,
        "seq": 0,
        "actions": 0,
        "score": dict.fromkeys(teams, 0),
        "shots": dict.fromkeys(teams, 0),
        "xt": dict.fromkeys(teams, 0.0),
        "timeline": [],
    }


def already_applied(state: dict[str, Any], seq: int) -> bool:
    return seq <= int(state["seq"])


def apply(
    state: dict[str, Any], action: StreamedAction, seq: int, xt_value: float | None,
    meta: dict[str, Any],
) -> dict[str, Any]:  # fmt: skip
    """Return the state after ``action`` (stream sequence ``seq``); ``state`` is unchanged.

    Score: successful shots of any kind, plus own goals for the other team, periods 1-4
    (research 004 §5). Shots: shots of any kind, periods 1-4. xT: sum and timeline of rated
    actions.
    """
    # Copy only what changes: deep-copying the timeline made late-match actions slow.
    new = {**state, "seq": seq, "actions": state["actions"] + 1}
    for totals in ("score", "shots", "xt"):
        new[totals] = dict(state[totals])
    new["timeline"] = list(state["timeline"])
    team = action.team_id
    if team is None or team not in new["score"]:
        return new
    if action.period_id <= _LAST_REGULAR_PERIOD:
        if action.type_id in _SHOTS:
            new["shots"][team] += 1
            if action.result_id == _SUCCESS:
                new["score"][team] += 1
        if action.result_id == _OWNGOAL:
            other = meta["away_team_id"] if team == meta["home_team_id"] else meta["home_team_id"]
            new["score"][other] += 1
    if xt_value is not None:
        new["xt"][team] += xt_value
        new["timeline"].append([action.period_id, action.time_seconds, team, xt_value])
    return new


def xt_value(model: xt.XTModel, action: StreamedAction, home_team_id: str) -> float | None:
    """xT of one action, oriented for its team; ``None`` where xT doesn't rate it.

    Equals ``xt.rate(model, play_left_to_right(frame, home_team_id))`` for the action, without
    building a DataFrame (a scalar lookup is ~100x faster per action).
    """
    if action.type_id not in _MOVES or action.result_id != _SUCCESS:
        return None
    x0, y0, x1, y1 = action.start_x, action.start_y, action.end_x, action.end_y
    if any(math.isnan(c) for c in (x0, y0, x1, y1)):  # missing (NaN, as in to_frame)
        return None
    if action.team_id != home_team_id:  # play_left_to_right
        x0, x1 = config.field_length - x0, config.field_length - x1
        y0, y1 = config.field_width - y0, config.field_width - y1
    return float(model.grid[_cell(model, x1, y1)] - model.grid[_cell(model, x0, y0)])


def _cell(model: xt.XTModel, x: float, y: float) -> tuple[int, int]:
    """``xt.cell`` for one location (same truncation and clipping)."""
    col = min(max(int(x / config.field_length * model.l), 0), model.l - 1)
    row = min(max(int(y / config.field_width * model.w), 0), model.w - 1)
    return model.w - 1 - row, col


# --- processing ------------------------------------------------------------------------------


def _game_id(msg: Msg) -> str:
    return msg.subject.split(".")[3]  # spadl.v1.match.<game_id>.action


class Processors:
    """The two processors, sharing a connection, the model and a metadata cache."""

    def __init__(self, js: JetStreamContext, model: xt.XTModel) -> None:
        self.js = js
        self.model = model
        self._meta: dict[str, dict[str, Any]] = {}
        self._no_metadata: set[str] = set()  # e.g. matches published before spec 005
        self._matches: KeyValue | None = None
        self._state: KeyValue | None = None

    async def setup(self) -> None:
        await stream.ensure_streams(self.js)
        self._matches = await stream.bucket(self.js, stream.MATCHES)
        self._state = await stream.bucket(self.js, stream.MATCH_STATE)

    async def metadata(self, game_id: str) -> dict[str, Any] | None:
        if game_id not in self._meta:
            assert self._matches is not None
            try:
                entry = await self._matches.get(game_id)
            except KeyNotFoundError:
                return None
            if entry.value is None:
                return None
            self._meta[game_id] = json.loads(entry.value)
        return self._meta[game_id]

    async def _metadata_or_skip(self, msg: Msg, game_id: str) -> dict[str, Any] | None:
        """The match's metadata, or ``None`` after terminating the message.

        ``replay`` writes ``MATCHES`` (and waits for the ack) before publishing any action, so
        metadata missing at delivery is missing for good (e.g. matches published before
        spec 005). Retrying would stall the in-order match-state consumer.
        """
        meta = None if game_id in self._no_metadata else await self.metadata(game_id)
        if meta is None:
            if game_id not in self._no_metadata:
                logger.warning(
                    "no metadata for game_id=%s in %s; skipping it", game_id, stream.MATCHES
                )
                self._no_metadata.add(game_id)
            await msg.term()
        return meta

    async def handle_xt(self, msg: Msg) -> None:
        game_id = _game_id(msg)
        meta = await self._metadata_or_skip(msg, game_id)
        if meta is None:
            return
        action = stream.decode(msg.data)
        value = xt_value(self.model, action, meta["home_team_id"])
        payload = {"key": action.key, "revision": 0, "model": self.model.version, "xt": value}
        await self.js.publish(
            f"spadl.v1.match.{game_id}.xt",
            json.dumps(payload).encode(),
            headers={
                "Nats-Msg-Id": f"{game_id}:{action.key}:xt:{self.model.version}",
                "Spadl-Schema": stream.SCHEMA,
            },
        )
        await msg.ack()

    async def handle_state(self, msg: Msg) -> None:
        assert self._state is not None
        game_id = _game_id(msg)
        meta = await self._metadata_or_skip(msg, game_id)
        if meta is None:
            return
        seq = msg.metadata.sequence.stream
        try:
            entry = await self._state.get(game_id)
            state, revision = json.loads(entry.value or b"{}"), entry.revision
        except KeyNotFoundError:
            state, revision = initial_state(game_id, meta), None
        if already_applied(state, seq):  # redelivered after a crash
            await msg.ack()
            return
        action = stream.decode(msg.data)
        new = apply(state, action, seq, xt_value(self.model, action, meta["home_team_id"]), meta)
        data = json.dumps(new).encode()
        # Compare-and-set: raises KeyWrongLastSequenceError if someone else wrote meanwhile.
        if revision is None:
            await self._state.create(game_id, data)
        else:
            await self._state.update(game_id, data, last=revision)
        await self.js.publish(
            f"spadl.v1.match.{game_id}.state",
            data,
            headers={"Nats-Msg-Id": f"{game_id}:state:{seq}", "Spadl-Schema": stream.SCHEMA},
        )
        await msg.ack()


async def consume(
    js: JetStreamContext,
    durable: str,
    handler: Callable[[Msg], Awaitable[None]],
    stop: asyncio.Event,
    subject: str = ACTIONS_SUBJECT,
    ack_wait: float = 30.0,
    batch: int = 100,
    in_order: bool = False,
) -> None:
    """Run ``handler`` on each message of a durable pull consumer until ``stop`` is set.

    ``in_order``: one message outstanding at a time (``max_ack_pending=1``), so a failed
    message is retried before any later one: required by the match-state processor, whose
    sequence check would otherwise skip it. A handler error naks the message (retry in 1 s).
    """
    sub = await js.pull_subscribe(
        subject,
        durable=durable,
        config=ConsumerConfig(
            durable_name=durable,
            ack_policy=AckPolicy.EXPLICIT,
            ack_wait=ack_wait,
            max_ack_pending=1 if in_order else 1000,
            filter_subject=subject,
        ),
    )
    try:
        while not stop.is_set():
            try:
                messages = await sub.fetch(1 if in_order else batch, timeout=1)
            except (asyncio.TimeoutError, TimeoutError):  # nats-py raises either; same in 3.11+
                continue
            for msg in messages:
                try:
                    await handler(msg)
                except Exception:
                    logger.exception("%s: failed on %s; retrying", durable, msg.subject)
                    await msg.nak(delay=1)
    finally:
        await sub.unsubscribe()
