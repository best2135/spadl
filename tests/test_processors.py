"""Match-state rules and per-action xT (spec 005), without a server."""

import asyncio
import math
from typing import Any

import numpy as np
import pytest

from spadlstream import processors, spadl
from spadlstream.models import xt
from spadlstream.spadl import StreamedAction

from .spadl.kloppy_helpers import dataset

META = {"schema": "v1", "game_id": "g", "provider": "statsbomb", "home_team_id": "home",
        "away_team_id": "away", "teams": []}  # fmt: skip


def action(type_name: str, result: str = "success", team: str = "home", period: int = 1,
           t: float = 1.0, **kw: Any) -> StreamedAction:  # fmt: skip
    fields: dict[str, Any] = dict(
        game_id="g", original_event_id="e", period_id=period, time_seconds=t, team_id=team,
        player_id="p", start_x=10.0, start_y=34.0, end_x=60.0, end_y=34.0,
        type_id=spadl.actiontypes.index(type_name), result_id=spadl.results.index(result),
        bodypart_id=0,
    )  # fmt: skip
    fields.update(kw)
    return StreamedAction(key=f"statsbomb:{t}", **fields)


def apply_all(actions: list[tuple[StreamedAction, float | None]]) -> dict[str, Any]:
    state = processors.initial_state("g", META)
    for seq, (a, value) in enumerate(actions, start=1):
        state = processors.apply(state, a, seq, value, META)
    return state


def test_match_metadata() -> None:
    meta = processors.match_metadata(dataset([]).metadata, game_id=7, provider="statsbomb")
    assert (meta["home_team_id"], meta["away_team_id"]) == ("home", "away")
    assert meta["game_id"] == "7" and meta["schema"] == "v1"
    assert [t["ground"] for t in meta["teams"]] == ["home", "away"]


def test_score_shots_and_own_goals() -> None:
    state = apply_all([
        (action("shot", "success"), None),
        (action("shot_penalty", "success", team="away"), None),
        (action("shot_freekick", "fail"), None),
        (action("bad_touch", "owngoal", team="away"), None),  # counts for home
        (action("shot_penalty", "success", period=5), None),  # shoot-out: not counted
        (action("pass"), None),
    ])  # fmt: skip
    assert state["score"] == {"home": 2, "away": 1}
    assert state["shots"] == {"home": 2, "away": 1}
    assert (state["actions"], state["seq"]) == (6, 6)


def test_xt_totals_and_timeline() -> None:
    state = apply_all([(action("pass", t=5.0), 0.25), (action("pass", team="away", t=7.5), -0.5),
                       (action("pass", t=9.0), None)])  # fmt: skip
    assert state["xt"] == {"home": 0.25, "away": -0.5}
    assert state["timeline"] == [[1, 5.0, "home", 0.25], [1, 7.5, "away", -0.5]]


def test_apply_does_not_modify_input() -> None:
    state = processors.initial_state("g", META)
    processors.apply(state, action("shot"), 1, 0.5, META)
    assert state == processors.initial_state("g", META)


def test_xt_value_orients_away_actions() -> None:
    model = xt.XTModel(grid=np.tile(np.arange(16, dtype=float), (12, 1)))  # value = column
    forward = action("pass", start_x=10.0, end_x=60.0)
    assert processors.xt_value(model, forward, "home") == 9 - 1
    # The away team attacks right to left in our SPADL: 10 -> 60 is backwards for them.
    away = action("pass", team="away", start_x=10.0, end_x=60.0)
    assert processors.xt_value(model, away, "home") == (15 - 9) - (15 - 1)
    assert processors.xt_value(model, action("shot"), "home") is None
    assert processors.xt_value(model, action("pass", start_x=math.nan), "home") is None


def test_xt_value_equals_batch_rate() -> None:
    """The scalar lookup equals xt.rate on play_left_to_right frames, edges included."""
    rng = np.random.default_rng(0)
    model = xt.load()
    coordinates = [0.0, 1e-9, 6.5625, 52.5, 104.999, 105.0, 105.5, -0.5, 34.0, 68.0, math.nan]
    actions = [
        action(
            str(rng.choice(["pass", "cross", "dribble", "take_on", "shot"])),
            str(rng.choice(["success", "fail"], p=[0.8, 0.2])),
            team=str(rng.choice(["home", "away"])),
            start_x=float(rng.choice([*coordinates, *rng.uniform(0, 105, 5)])),
            start_y=float(rng.choice([*coordinates, *rng.uniform(0, 68, 5)])),
            end_x=float(rng.choice([*coordinates, *rng.uniform(0, 105, 5)])),
            end_y=float(rng.choice([*coordinates, *rng.uniform(0, 68, 5)])),
        )
        for _ in range(2000)
    ]
    batch = xt.rate(model, spadl.play_left_to_right(spadl.to_frame(actions), "home"))
    live = [processors.xt_value(model, a, "home") for a in actions]
    assert [None if math.isnan(v) else float(v) for v in batch] == live  # exact
    assert sum(v is not None for v in live) > 500


@pytest.mark.parametrize(("seq", "applies"), [(3, False), (4, False), (5, True)])
def test_already_applied(seq: int, applies: bool) -> None:
    state = {**processors.initial_state("g", META), "seq": 4}
    assert processors.already_applied(state, seq) is not applies


class FakeMsg:
    def __init__(self, game_id: str) -> None:
        self.subject = f"spadl.v1.match.{game_id}.action"
        self.calls: list[str] = []

    async def term(self) -> None:
        self.calls.append("term")

    async def nak(self, delay: float | None = None) -> None:
        self.calls.append("nak")

    async def ack(self) -> None:
        self.calls.append("ack")


def test_missing_metadata_is_skipped_at_once(caplog: pytest.LogCaptureFixture) -> None:
    """Regression: retrying stalled the in-order consumer ~10 s per match without metadata."""
    procs = processors.Processors(js=None, model=xt.XTModel(grid=np.zeros((12, 16))))  # type: ignore[arg-type]

    async def no_metadata(game_id: str) -> None:
        return None

    procs.metadata = no_metadata  # type: ignore[method-assign]
    procs._state = object()  # type: ignore[assignment]  # not reached without metadata
    msgs = [FakeMsg("old"), FakeMsg("old")]
    for msg in msgs:
        asyncio.run(procs.handle_state(msg))  # type: ignore[arg-type]
    assert [m.calls for m in msgs] == [["term"], ["term"]]
    assert caplog.text.count("no metadata for game_id=old") == 1
