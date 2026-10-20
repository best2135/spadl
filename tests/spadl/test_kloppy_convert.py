"""``from_kloppy`` pipeline: orientation, ordering, post-processing, output shape (spec 001)."""

import math
from typing import Any

import pandas as pd
import pytest
from kloppy.domain import (
    BodyPart,
    BodyPartQualifier,
    Orientation,
    PassResult,
    Point,
    Provider,
    ShotResult,
)

from spadlstream import spadl
from spadlstream.spadl.kloppy import COLUMNS

from .kloppy_helpers import A1, H1, H2, dataset, event

OK = PassResult.COMPLETE


def names(actions: pd.DataFrame) -> list[str]:
    return [spadl.actiontypes[t] for t in actions.type_id]


def pass_(seconds: float, at: tuple[float, float], to: tuple[float, float], **kw: Any) -> Any:
    return event("pass", seconds=seconds, at=at, result=OK, receiver_coordinates=Point(*to), **kw)


def test_columns_and_dtypes() -> None:
    actions = spadl.from_kloppy(dataset([pass_(1, (50, 30), (52, 30))]), game_id=7)
    assert list(actions.columns) == COLUMNS
    for column in ["action_id", "period_id", "type_id", "result_id", "bodypart_id"]:
        assert actions[column].dtype == "int64", column
    for column in ["time_seconds", "start_x", "start_y", "end_x", "end_y"]:
        assert actions[column].dtype == "float64", column
    for column in ["game_id", "original_event_id", "team_id", "player_id"]:
        assert actions[column].dtype == object, column
    row = actions.iloc[0]
    assert (row.game_id, row.team_id, row.player_id) == (7, "home", "h1")
    assert (row.start_x, row.start_y, row.end_x, row.end_y) == (50, 30, 52, 30)


def test_empty_dataset() -> None:
    actions = spadl.from_kloppy(dataset([]))
    assert list(actions.columns) == COLUMNS
    assert actions.empty
    assert actions.type_id.dtype == "int64"


@pytest.mark.parametrize(
    ("explicit", "metadata", "expected"),
    [(None, None, None), (None, "m1", "m1"), (5, "m1", 5)],
)
def test_game_id(explicit: int | None, metadata: str | None, expected: object) -> None:
    ds = dataset([pass_(1, (50, 30), (52, 30))], game_id=metadata)
    assert spadl.from_kloppy(ds, game_id=explicit).game_id.tolist() == [expected]


def test_missing_team_and_player_are_none() -> None:
    actions = spadl.from_kloppy(dataset([event("foul_committed", player=None, at=None)]))
    row = actions.iloc[0]
    assert row.team_id is None and row.player_id is None
    assert math.isnan(row.start_x) and math.isnan(row.end_y)


def test_non_actions_dropped_and_ids_renumbered() -> None:
    events = [
        pass_(1, (50, 30), (51, 30), event_id="keep1"),
        event("recovery", seconds=2),
        event("pass", seconds=3, result=None),
        pass_(4, (51, 30), (52, 30), event_id="keep2"),
    ]
    actions = spadl.from_kloppy(dataset(events))
    assert actions.original_event_id.tolist() == ["keep1", "keep2"]
    assert actions.action_id.tolist() == [0, 1]


def test_stable_sort_by_period_then_time() -> None:
    events = [
        pass_(5, (50, 30), (50, 31), period=2, event_id="p2"),
        pass_(9, (50, 30), (50, 31), event_id="p1-late"),
        pass_(3, (50, 30), (50, 31), event_id="tie-a"),
        pass_(3, (50, 30), (50, 31), event_id="tie-b"),
    ]
    actions = spadl.from_kloppy(dataset(events))
    assert actions.original_event_id.tolist() == ["tie-a", "tie-b", "p1-late", "p2"]


def test_clearance_ends_where_next_action_starts() -> None:
    events = [
        event("clearance", seconds=1, at=(10, 30), player=A1),
        pass_(2, (60, 40), (60, 41), player=H1),
        event("clearance", seconds=3, at=(60, 41), player=A1),
    ]
    actions = spadl.from_kloppy(dataset(events))
    assert (actions.end_x[0], actions.end_y[0]) == (60, 40)
    # The last action has no successor: its end stays at its own start.
    assert (actions.end_x[2], actions.end_y[2]) == (60, 41)


def test_dribble_inserted_between_same_team_actions() -> None:
    events = [pass_(1, (30, 30), (40, 30), event_id="a"), pass_(3, (45, 30), (60, 30), player=H2)]
    actions = spadl.from_kloppy(dataset(events), game_id=1)
    assert names(actions) == ["pass", "dribble", "pass"]
    assert actions.action_id.tolist() == [0, 1, 2]
    dribble = actions.iloc[1]
    assert (dribble.start_x, dribble.start_y, dribble.end_x, dribble.end_y) == (40, 30, 45, 30)
    assert dribble.time_seconds == 2
    assert (dribble.team_id, dribble.player_id) == ("home", "h2")
    assert spadl.results[dribble.result_id] == "success"
    assert spadl.bodyparts[dribble.bodypart_id] == "foot"
    assert pd.isna(dribble.original_event_id)


@pytest.mark.parametrize(
    "second",
    [
        pytest.param(dict(player=A1), id="other-team"),
        pytest.param(dict(at=(42, 30)), id="shorter-than-3m"),
        pytest.param(dict(at=(100.1, 30)), id="longer-than-60m"),
        pytest.param(dict(seconds=11), id="10s-or-more-later"),
        pytest.param(dict(period=2), id="other-period"),
    ],
)
def test_no_dribble(second: dict[str, Any]) -> None:
    kwargs: dict[str, Any] = {"seconds": 3, "at": (45, 30), "player": H2, **second}
    events = [pass_(1, (30, 30), (40, 30)), pass_(to=(60, 30), **kwargs)]
    assert "dribble" not in names(spadl.from_kloppy(dataset(events)))


@pytest.mark.parametrize(
    "next_event",
    [
        pytest.param(dict(kind="foul_committed"), id="next-is-foul"),
        # socceraction's `not_headed_shot` excludes every shot and every headed action
        # (socceraction#953, bug C). Reproduced on purpose (spec 001, decision 1).
        pytest.param(dict(kind="shot", result=ShotResult.SAVED), id="next-is-shot"),
        pytest.param(
            dict(kind="pass", result=OK, qualifiers=[BodyPartQualifier(BodyPart.HEAD)]),
            id="next-is-headed",
        ),
    ],
)
def test_no_dribble_before(next_event: dict[str, Any]) -> None:
    kind = next_event.pop("kind")
    events = [pass_(1, (30, 30), (40, 30)), event(kind, seconds=3, at=(45, 30), **next_event)]
    assert "dribble" not in names(spadl.from_kloppy(dataset(events)))


def test_home_team_attacks_left_to_right_in_both_periods() -> None:
    """Regression for research 002 surprise D (socceraction used HOME_AWAY, mirroring period 2)."""
    # In HOME_AWAY, the home team attacks right-to-left in period 2: x=5 is near their target goal.
    shot = event("shot", period=2, at=(5, 34), result=ShotResult.GOAL)
    actions = spadl.from_kloppy(dataset([shot], orientation=Orientation.HOME_AWAY))
    assert actions.start_x[0] > 52.5


def test_rejects_non_event_dataset() -> None:
    with pytest.raises(TypeError, match="EventDataset"):
        spadl.from_kloppy(pd.DataFrame())  # type: ignore[arg-type]


def test_warns_for_unvalidated_provider() -> None:
    with pytest.warns(UserWarning, match="not been validated"):
        spadl.from_kloppy(dataset([pass_(1, (50, 30), (52, 30))], provider=Provider.OTHER))


def test_no_warning_for_statsbomb(recwarn: pytest.WarningsRecorder) -> None:
    spadl.from_kloppy(dataset([pass_(1, (50, 30), (52, 30))]))
    assert not [w for w in recwarn if issubclass(w.category, UserWarning)]


def test_clearance_end_into_integer_end_column() -> None:
    """Regression: with every end x an integer, end_x was int64 and setting a clearance's
    fractional end raised on pandas 3 (found by spec 002's streaming tests)."""
    events = [
        event("clearance", seconds=1, at=(10, 30), player=A1),
        pass_(2, (52.5, 34), (40, 34)),
    ]
    actions = spadl.from_kloppy(dataset(events))
    assert (actions.end_x[0], actions.end_y[0]) == (52.5, 34)
