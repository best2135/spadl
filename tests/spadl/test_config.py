"""SPADL constants must equal socceraction 1.5.3's ``spadl.config`` (spec 001).

The expected values are hard-coded so the test runs without socceraction installed.
"""

from collections.abc import Callable

import pandas as pd
import pytest

from spadlstream import spadl

SOCCERACTION_ACTIONTYPES = [
    "pass",
    "cross",
    "throw_in",
    "freekick_crossed",
    "freekick_short",
    "corner_crossed",
    "corner_short",
    "take_on",
    "foul",
    "tackle",
    "interception",
    "shot",
    "shot_penalty",
    "shot_freekick",
    "keeper_save",
    "keeper_claim",
    "keeper_punch",
    "keeper_pick_up",
    "clearance",
    "bad_touch",
    "non_action",
    "dribble",
    "goalkick",
]
SOCCERACTION_RESULTS = ["fail", "success", "offside", "owngoal", "yellow_card", "red_card"]
SOCCERACTION_BODYPARTS = ["foot", "head", "other", "head/other", "foot_left", "foot_right"]


@pytest.mark.parametrize(
    ("actual", "expected"),
    [
        (spadl.actiontypes, SOCCERACTION_ACTIONTYPES),
        (spadl.results, SOCCERACTION_RESULTS),
        (spadl.bodyparts, SOCCERACTION_BODYPARTS),
    ],
    ids=["actiontypes", "results", "bodyparts"],
)
def test_names_equal_socceraction(actual: list[str], expected: list[str]) -> None:
    assert actual == expected


@pytest.mark.parametrize(
    ("name", "expected_id"),
    [("pass", 0), ("non_action", 20), ("dribble", 21), ("goalkick", 22)],
)
def test_actiontype_ids(name: str, expected_id: int) -> None:
    assert spadl.actiontypes.index(name) == expected_id


def test_pitch_size() -> None:
    assert (spadl.field_length, spadl.field_width) == (105.0, 68.0)


@pytest.mark.parametrize(
    ("make_df", "names", "prefix"),
    [
        (spadl.actiontypes_df, SOCCERACTION_ACTIONTYPES, "type"),
        (spadl.results_df, SOCCERACTION_RESULTS, "result"),
        (spadl.bodyparts_df, SOCCERACTION_BODYPARTS, "bodypart"),
    ],
    ids=["actiontypes_df", "results_df", "bodyparts_df"],
)
def test_lookup_dataframes(
    make_df: Callable[[], pd.DataFrame], names: list[str], prefix: str
) -> None:
    expected = pd.DataFrame({f"{prefix}_id": range(len(names)), f"{prefix}_name": names}).astype(
        {f"{prefix}_id": "int64"}
    )
    pd.testing.assert_frame_equal(make_df(), expected)
