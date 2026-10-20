"""``spadlstream.stream``: message encoding and replay logic, without a server (spec 003)."""

import asyncio
import json
import math
from typing import Any

import pytest
from nats.js.errors import NotFoundError

from spadlstream import spadl, stream
from spadlstream.spadl import StreamedAction


def action(key: str, period: int = 1, t: float = 0.0, **kw: Any) -> StreamedAction:
    fields: dict[str, Any] = dict(
        game_id="g1", original_event_id=key, period_id=period, time_seconds=t, team_id="home",
        player_id="h1", start_x=1.5, start_y=2.0, end_x=3.25, end_y=4.0, type_id=0, result_id=1,
        bodypart_id=5,
    )  # fmt: skip
    fields.update(kw)
    return StreamedAction(key=f"statsbomb:{key}", **fields)


@pytest.mark.parametrize(
    "a",
    [
        pytest.param(action("e1"), id="pass"),
        pytest.param(action("e2", start_x=math.nan, end_y=math.nan, player_id=None), id="missing"),
        pytest.param(action("a>b#dribble", original_event_id=None, type_id=21), id="dribble"),
        pytest.param(action("e3", game_id=7584), id="int-game-id"),
    ],
)
def test_encode_decode_round_trip(a: StreamedAction) -> None:
    headers, payload = stream.encode(a, "statsbomb")
    decoded = stream.decode(payload)
    for field, value in vars(a).items():
        got = getattr(decoded, field)
        if isinstance(value, float) and math.isnan(value):
            assert math.isnan(got), field
        else:
            assert got == value, field
    assert headers == {"Nats-Msg-Id": f"{a.game_id}:{a.key}:0", "Spadl-Schema": "v1"}


def test_payload_uses_names_and_null() -> None:
    _, payload = stream.encode(action("e2", start_x=math.nan), "statsbomb")
    message = json.loads(payload)
    assert message["key"] == "statsbomb:e2"
    assert (message["provider"], message["revision"]) == ("statsbomb", 0)
    body = message["action"]
    assert (body["type"], body["result"], body["bodypart"]) == ("pass", "success", "foot_right")
    assert "type_id" not in body and "key" not in body
    assert body["start_x"] is None


@pytest.mark.parametrize("game_id", ["7584", "7584-demo2", "a_b"])
def test_subject(game_id: str) -> None:
    assert stream.subject(game_id) == f"spadl.v1.match.{game_id}.action"


@pytest.mark.parametrize("game_id", ["", "75.84", "*", ">", "a b"])
def test_invalid_game_id(game_id: str) -> None:
    with pytest.raises(ValueError, match="game_id"):
        stream.subject(game_id)


class Ack:
    def __init__(self, duplicate: bool) -> None:
        self.duplicate = duplicate or None


class FakeJetStream:
    """Just enough of nats-py's JetStreamContext for ``stream.replay``."""

    def __init__(self, stored: list[bytes] | None = None) -> None:
        self.published: list[tuple[str, bytes, dict[str, str]]] = []
        self.ids: set[str] = set()
        self.stored = list(stored or [])

    async def stream_info(self, name: str) -> Any:
        raise NotFoundError

    async def add_stream(self, config: Any) -> None:
        self.config = config

    async def get_last_msg(self, name: str, subject: str) -> Any:
        if not self.stored:
            raise NotFoundError
        return type("Msg", (), {"data": self.stored[-1]})()

    async def publish(self, subject: str, payload: bytes, headers: dict[str, str]) -> Ack:
        duplicate = headers["Nats-Msg-Id"] in self.ids
        self.ids.add(headers["Nats-Msg-Id"])
        self.published.append((subject, payload, headers))
        return Ack(duplicate)


class Clock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(round(seconds, 9))
        self.now += seconds


def replay(js: FakeJetStream, actions: list[StreamedAction], **kw: Any) -> stream.ReplayResult:
    clock = Clock()
    kw.setdefault("speed", None)
    result = asyncio.run(stream.replay(js, actions, game_id="g1", provider="statsbomb",  # type: ignore[arg-type]
                                       sleep=clock.sleep, clock=clock, **kw))  # fmt: skip
    replay.sleeps = clock.sleeps  # type: ignore[attr-defined]
    return result


ACTIONS = [action("a", 1, 0), action("b", 1, 10), action("c", 1, 30), action("d", 2, 0),
           action("e", 2, 5)]  # fmt: skip


def keys(js: FakeJetStream) -> list[str]:
    return [json.loads(p)["key"].split(":")[1] for _, p, _ in js.published]


def test_replay_publishes_in_order_and_creates_stream() -> None:
    js = FakeJetStream()
    result = replay(js, ACTIONS)
    assert keys(js) == ["a", "b", "c", "d", "e"]
    assert {s for s, _, _ in js.published} == {"spadl.v1.match.g1.action"}
    assert (result.published, result.duplicates, result.skipped) == (5, 0, 0)
    assert js.config.duplicate_window == 6 * 3600
    assert replay.sleeps == []  # type: ignore[attr-defined]  # speed max


def test_replay_timing_at_speed_10() -> None:
    replay(FakeJetStream(), ACTIONS, speed=10)
    # match-time gaps /10 within a period; no wait across the period change
    assert replay.sleeps == [0.0, 1.0, 2.0, 0.0, 0.5]  # type: ignore[attr-defined]


def test_replay_start_skips_earlier_actions() -> None:
    js = FakeJetStream()
    result = replay(js, ACTIONS, start=(2, 0.0))
    assert keys(js) == ["d", "e"]
    assert result.skipped == 3


def test_replay_resumes_after_last_stored_key() -> None:
    _, stored = stream.encode(ACTIONS[2], "statsbomb")
    js = FakeJetStream(stored=[stored])
    result = replay(js, ACTIONS)
    assert keys(js) == ["d", "e"]
    assert (result.published, result.skipped) == (2, 3)


def test_replay_of_complete_match_publishes_nothing() -> None:
    _, stored = stream.encode(ACTIONS[-1], "statsbomb")
    js = FakeJetStream(stored=[stored])
    assert replay(js, ACTIONS).published == 0
    assert js.published == []


def test_replay_rejects_unknown_stored_key() -> None:
    _, stored = stream.encode(action("zzz"), "statsbomb")
    with pytest.raises(ValueError, match="statsbomb:zzz"):
        replay(FakeJetStream(stored=[stored]), ACTIONS)


def test_duplicates_are_counted() -> None:
    js = FakeJetStream()
    result = replay(js, [ACTIONS[0], ACTIONS[0]])
    assert (result.published, result.duplicates) == (1, 1)


def test_stream_dataset_matches_converter() -> None:
    from kloppy.domain import PassResult, Point

    from .spadl.kloppy_helpers import dataset, event

    ds = dataset([event("pass", seconds=1, at=(30, 30), result=PassResult.COMPLETE,
                        receiver_coordinates=Point(40, 30))])  # fmt: skip
    streamed = list(spadl.stream_dataset(ds, game_id=3))
    assert [a.game_id for a in streamed] == [3]
