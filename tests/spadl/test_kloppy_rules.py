"""Per-event mapping rules of the kloppy → SPADL converter (research 002 §1)."""

from typing import Any

import pytest
from kloppy.domain import (
    BodyPart,
    BodyPartQualifier,
    CardQualifier,
    CardType,
    DuelQualifier,
    DuelResult,
    DuelType,
    GoalkeeperActionType,
    GoalkeeperQualifier,
    InterceptionResult,
    PassQualifier,
    PassResult,
    PassType,
    Point,
    SetPieceQualifier,
    SetPieceType,
    ShotResult,
    TakeOnResult,
)

from spadlstream.spadl.kloppy import _end_location, _parse_bodypart, _parse_event

from .kloppy_helpers import event

SET_PIECE = SetPieceQualifier
PASS = PassQualifier
BODY = BodyPartQualifier
CROSSED = [PassType.CHIPPED_PASS, PassType.CROSS, PassType.HIGH_PASS, PassType.LONG_BALL]
OK = PassResult.COMPLETE

# (kloppy event kind, result, qualifiers) -> (SPADL type, result, bodypart)
CASES: list[tuple[str, str, Any, list[Any], tuple[str, str, str]]] = [
    # Pass: set pieces and pass types
    ("pass plain", "pass", OK, [], ("pass", "success", "foot")),
    *[
        (
            f"free kick {t.name}",
            "pass",
            OK,
            [SET_PIECE(SetPieceType.FREE_KICK), PASS(t)],
            ("freekick_crossed", "success", "foot"),
        )
        for t in CROSSED
    ],
    (
        "free kick short",
        "pass",
        OK,
        [SET_PIECE(SetPieceType.FREE_KICK)],
        ("freekick_short", "success", "foot"),
    ),
    *[
        (
            f"corner {t.name}",
            "pass",
            OK,
            [SET_PIECE(SetPieceType.CORNER_KICK), PASS(t)],
            ("corner_crossed", "success", "foot"),
        )
        for t in CROSSED
    ],
    (
        "corner short",
        "pass",
        OK,
        [SET_PIECE(SetPieceType.CORNER_KICK)],
        ("corner_short", "success", "foot"),
    ),
    ("goal kick", "pass", OK, [SET_PIECE(SetPieceType.GOAL_KICK)], ("goalkick", "success", "foot")),
    (
        "throw-in is bodypart other",
        "pass",
        OK,
        [SET_PIECE(SetPieceType.THROW_IN), BODY(BodyPart.RIGHT_FOOT)],
        ("throw_in", "success", "other"),
    ),
    (
        "kick-off is a pass",
        "pass",
        OK,
        [SET_PIECE(SetPieceType.KICK_OFF)],
        ("pass", "success", "foot"),
    ),
    ("open-play cross", "pass", OK, [PASS(PassType.CROSS)], ("cross", "success", "foot")),
    ("headed pass", "pass", OK, [BODY(BodyPart.HEAD)], ("pass", "success", "head")),
    (
        "keeper arm pass is other",
        "pass",
        OK,
        [BODY(BodyPart.KEEPER_ARM)],
        ("pass", "success", "other"),
    ),
    # Pass: results
    ("pass incomplete", "pass", PassResult.INCOMPLETE, [], ("pass", "fail", "foot")),
    ("pass out", "pass", PassResult.OUT, [], ("pass", "fail", "foot")),
    ("pass offside", "pass", PassResult.OFFSIDE, [], ("pass", "offside", "foot")),
    ("pass without result is dropped", "pass", None, [], ("non_action", "success", "foot")),
    # Shot
    ("shot saved", "shot", ShotResult.SAVED, [], ("shot", "fail", "foot")),
    ("shot goal", "shot", ShotResult.GOAL, [], ("shot", "success", "foot")),
    (
        "shot free kick",
        "shot",
        ShotResult.POST,
        [SET_PIECE(SetPieceType.FREE_KICK)],
        ("shot_freekick", "fail", "foot"),
    ),
    (
        "penalty",
        "shot",
        ShotResult.GOAL,
        [SET_PIECE(SetPieceType.PENALTY)],
        ("shot_penalty", "success", "foot"),
    ),
    ("own goal is a bad touch", "shot", ShotResult.OWN_GOAL, [], ("bad_touch", "owngoal", "foot")),
    ("headed shot", "shot", ShotResult.OFF_TARGET, [BODY(BodyPart.HEAD)], ("shot", "fail", "head")),
    # Take-on
    ("take-on complete", "take_on", TakeOnResult.COMPLETE, [], ("take_on", "success", "foot")),
    ("take-on incomplete", "take_on", TakeOnResult.INCOMPLETE, [], ("take_on", "fail", "foot")),
    ("take-on without result", "take_on", None, [], ("take_on", "fail", "foot")),
    # Carry
    ("carry", "carry", None, [], ("dribble", "success", "foot")),
    # Interception
    (
        "interception won",
        "interception",
        InterceptionResult.SUCCESS,
        [],
        ("interception", "success", "foot"),
    ),
    (
        "interception lost",
        "interception",
        InterceptionResult.LOST,
        [],
        ("interception", "fail", "foot"),
    ),
    (
        "interception out",
        "interception",
        InterceptionResult.OUT,
        [],
        ("interception", "fail", "foot"),
    ),
    (
        "interception without result",
        "interception",
        None,
        [BODY(BodyPart.HEAD)],
        ("interception", "success", "head"),
    ),
    # Foul
    ("foul", "foul_committed", None, [], ("foul", "fail", "foot")),
    (
        "foul first yellow",
        "foul_committed",
        None,
        [CardQualifier(CardType.FIRST_YELLOW)],
        ("foul", "yellow_card", "foot"),
    ),
    (
        "foul second yellow is red",
        "foul_committed",
        None,
        [CardQualifier(CardType.SECOND_YELLOW)],
        ("foul", "red_card", "foot"),
    ),
    (
        "foul red",
        "foul_committed",
        None,
        [CardQualifier(CardType.RED)],
        ("foul", "red_card", "foot"),
    ),
    # Duel
    (
        "ground duel won",
        "duel",
        DuelResult.WON,
        [DuelQualifier(DuelType.GROUND)],
        ("tackle", "success", "foot"),
    ),
    (
        "ground duel lost",
        "duel",
        DuelResult.LOST,
        [DuelQualifier(DuelType.GROUND)],
        ("tackle", "fail", "foot"),
    ),
    (
        "ground loose-ball duel",
        "duel",
        DuelResult.WON,
        [DuelQualifier(DuelType.GROUND), DuelQualifier(DuelType.LOOSE_BALL)],
        ("non_action", "success", "foot"),
    ),
    (
        "aerial duel",
        "duel",
        DuelResult.WON,
        [DuelQualifier(DuelType.AERIAL)],
        ("non_action", "success", "foot"),
    ),
    # Clearance, miscontrol
    ("clearance", "clearance", None, [], ("clearance", "success", "foot")),
    (
        "headed clearance",
        "clearance",
        None,
        [BODY(BodyPart.HEAD)],
        ("clearance", "success", "head"),
    ),
    ("miscontrol", "miscontrol", None, [], ("bad_touch", "fail", "foot")),
    # Goalkeeper: later qualifiers override earlier ones
    (
        "keeper save",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.SAVE)],
        ("keeper_save", "success", "other"),
    ),
    (
        "keeper claim",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.CLAIM)],
        ("keeper_claim", "success", "other"),
    ),
    (
        "keeper smother",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.SMOTHER)],
        ("keeper_claim", "success", "other"),
    ),
    (
        "keeper punch",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.PUNCH)],
        ("keeper_punch", "success", "other"),
    ),
    (
        "keeper pick-up",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.PICK_UP)],
        ("keeper_pick_up", "success", "other"),
    ),
    (
        "keeper save then pick-up",
        "goalkeeper_event",
        None,
        [
            GoalkeeperQualifier(GoalkeeperActionType.SAVE),
            GoalkeeperQualifier(GoalkeeperActionType.PICK_UP),
        ],
        ("keeper_pick_up", "success", "other"),
    ),
    (
        "keeper reflex only",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.REFLEX)],
        ("non_action", "success", "other"),
    ),
    (
        "keeper save attempt only",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.SAVE_ATTEMPT)],
        ("non_action", "success", "other"),
    ),
    (
        "keeper save with head",
        "goalkeeper_event",
        None,
        [GoalkeeperQualifier(GoalkeeperActionType.SAVE), BODY(BodyPart.HEAD)],
        ("keeper_save", "success", "head"),
    ),
    # Everything else
    ("recovery", "recovery", None, [], ("non_action", "success", "foot")),
    ("pressure", "pressure_event", None, [], ("non_action", "success", "foot")),
    ("generic", "generic", None, [], ("non_action", "success", "foot")),
]


@pytest.mark.parametrize(
    ("kind", "result", "qualifiers", "expected"),
    [case[1:] for case in CASES],
    ids=[case[0] for case in CASES],
)
def test_parse_event(
    kind: str, result: Any, qualifiers: list[Any], expected: tuple[str, str, str]
) -> None:
    assert _parse_event(event(kind, result=result, qualifiers=qualifiers)) == expected


@pytest.mark.parametrize(
    ("bodyparts", "expected"),
    [
        ([BodyPart.HEAD], "head"),
        ([BodyPart.RIGHT_FOOT], "foot_right"),
        ([BodyPart.LEFT_FOOT], "foot_left"),
        ([BodyPart.CHEST], "other"),
        ([BodyPart.OTHER], "other"),
        ([BodyPart.HEAD_OTHER], "head/other"),
        ([BodyPart.RIGHT_HAND], "default"),
        ([], "default"),
        ([BodyPart.LEFT_FOOT, BodyPart.HEAD], "head"),
        ([BodyPart.LEFT_FOOT, BodyPart.RIGHT_FOOT], "foot_right"),
    ],
)
def test_parse_bodypart(bodyparts: list[BodyPart], expected: str) -> None:
    assert _parse_bodypart(bodyparts, default="default") == expected


@pytest.mark.parametrize(
    ("kind", "kwargs", "at", "expected"),
    [
        ("pass", {"receiver_coordinates": Point(70, 20)}, (50, 30), (70, 20)),
        ("pass", {}, (50, 30), (50, 30)),
        ("carry", {"end_coordinates": Point(55, 31)}, (50, 30), (55, 31)),
        ("carry", {}, (50, 30), (50, 30)),
        ("shot", {"result_coordinates": Point(105, 34)}, (90, 30), (105, 34)),
        ("clearance", {}, (10, 30), (10, 30)),
        ("foul_committed", {}, None, (None, None)),
    ],
    ids=["pass", "pass-no-receiver", "carry", "carry-no-end", "shot", "other", "no-coordinates"],
)
def test_end_location(
    kind: str,
    kwargs: dict[str, Any],
    at: tuple[float, float] | None,
    expected: tuple[float | None, float | None],
) -> None:
    assert _end_location(event(kind, at=at, **kwargs)) == expected
