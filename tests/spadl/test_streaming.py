"""``StreamingConverter``: one event at a time, same output as ``from_kloppy`` (spec 002)."""

from typing import Any

import pandas as pd
import pytest
from kloppy.domain import Event, Orientation, PassResult, Point, ShotResult

from spadlstream import spadl

from .kloppy_helpers import A1, H2, dataset, event

OK = PassResult.COMPLETE


def pass_(seconds: float, at: tuple[float, float], to: tuple[float, float], **kw: Any) -> Event:
    return event("pass", seconds=seconds, at=at, result=OK, receiver_coordinates=Point(*to), **kw)


def stream(events: list[Event], **kw: Any) -> list[list[spadl.StreamedAction]]:
    """Per pushed event, the actions returned; the last entry is ``close()``."""
    ds = dataset(events, **kw)
    conv = spadl.StreamingConverter(ds.metadata, game_id=1)
    return [conv.push(e) for e in ds.events] + [conv.close()]


def types(actions: list[spadl.StreamedAction]) -> list[str]:
    return [spadl.actiontypes[a.type_id] for a in actions]


def assert_same_as_batch(events: list[Event], **kw: Any) -> None:
    streamed = [a for batch in stream(events, **kw) for a in batch]
    expected = spadl.from_kloppy(dataset(events, **kw), game_id=1)
    pd.testing.assert_frame_equal(spadl.to_frame(streamed), expected)


def test_first_action_is_held_and_non_actions_return_nothing() -> None:
    a, b = pass_(1, (30, 30), (31, 30), event_id="a"), pass_(2, (31, 30), (32, 30), event_id="b")
    out = stream([a, event("recovery", seconds=1.5), b])
    assert out[0] == [] and out[1] == []
    assert [x.key for x in out[2]] == ["statsbomb:a"]
    assert [x.key for x in out[3]] == ["statsbomb:b"]


def test_dribble_follows_previous_action() -> None:
    out = stream([pass_(1, (30, 30), (40, 30), event_id="a"),
                  pass_(3, (45, 30), (60, 30), player=H2, event_id="b")])  # fmt: skip
    assert types(out[1]) == ["pass", "dribble"]
    dribble = out[1][1]
    assert dribble.key == "statsbomb:a>b#dribble"
    assert dribble.original_event_id is None
    assert (dribble.start_x, dribble.end_x, dribble.player_id) == (40, 45, "h2")


@pytest.mark.parametrize(
    "second",
    [
        pytest.param(dict(player=A1), id="other-team"),
        pytest.param(dict(at=(42, 30)), id="shorter-than-3m"),
        pytest.param(dict(seconds=11), id="10s-or-more-later"),
        pytest.param(dict(period=2), id="other-period"),
    ],
)
def test_no_dribble(second: dict[str, Any]) -> None:
    kwargs: dict[str, Any] = {"seconds": 3, "at": (45, 30), "player": H2, **second}
    out = stream([pass_(1, (30, 30), (40, 30)), pass_(to=(60, 30), **kwargs)])
    assert types(out[1]) == ["pass"]


def test_clearance_end() -> None:
    out = stream([event("clearance", seconds=1, at=(10, 30), player=A1),
                  pass_(2, (60, 40), (60, 41)),
                  event("clearance", seconds=3, at=(60, 41), player=A1)])  # fmt: skip
    first, last = out[1][0], out[3][0]
    assert (first.end_x, first.end_y) == (60, 40)  # next action's start
    assert (last.end_x, last.end_y) == (60, 41)  # flushed by close(): its own start


def test_period_end_waits_for_next_period() -> None:
    """Decision 1: a period's last action is held until the next period starts."""
    clearance = event("clearance", period=1, seconds=2700, at=(10, 30), player=A1)
    kickoff = pass_(0, (52.5, 34), (40, 34), period=2)
    out = stream([clearance, kickoff])
    assert out[0] == []
    assert types(out[1]) == ["clearance"]
    assert (out[1][0].end_x, out[1][0].end_y) == (52.5, 34)
    assert_same_as_batch([clearance, kickoff])


@pytest.mark.parametrize(
    "events",
    [
        pytest.param(lambda: [pass_(1, (30, 30), (40, 30)), pass_(3, (45, 30), (60, 30))],
                     id="dribble"),
        pytest.param(lambda: [event("shot", period=2, at=(5, 34), result=ShotResult.GOAL)],
                     id="orientation"),
        pytest.param(lambda: [event("foul_committed", player=None, at=None)], id="no-coordinates"),
        pytest.param(lambda: [], id="empty"),
    ],
)  # fmt: skip
def test_same_as_batch(events: Any) -> None:
    assert_same_as_batch(events(), orientation=Orientation.HOME_AWAY)


def test_out_of_order_raises() -> None:
    ds = dataset([pass_(5, (30, 30), (31, 30)), pass_(4, (31, 30), (32, 30))])
    conv = spadl.StreamingConverter(ds.metadata)
    conv.push(ds.events[0])
    with pytest.raises(ValueError, match="out of order"):
        conv.push(ds.events[1])


def test_push_after_close_raises() -> None:
    ds = dataset([pass_(1, (30, 30), (31, 30))])
    conv = spadl.StreamingConverter(ds.metadata)
    conv.close()
    with pytest.raises(RuntimeError):
        conv.push(ds.events[0])


def test_game_id_defaults_to_metadata() -> None:
    ds = dataset([pass_(1, (30, 30), (31, 30))], game_id="g9")
    conv = spadl.StreamingConverter(ds.metadata)
    conv.push(ds.events[0])
    assert conv.close()[0].game_id == "g9"
