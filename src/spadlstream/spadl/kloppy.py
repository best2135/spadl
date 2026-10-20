"""kloppy event dataset → SPADL actions.

Ported from socceraction 1.5.3 (``socceraction/spadl/kloppy.py``), Copyright (c) 2019 KU Leuven
Machine Learning Research Group, MIT License. The mapping rules are unchanged (spec 001,
decision 1). Two deliberate differences, both from research 002:

1. The SPADL coordinate system is a kloppy ``CustomCoordinateSystem``; socceraction's
   ``CoordinateSystem`` subclass breaks on kloppy >= 3.17.
2. Orientation is ``STATIC_HOME_AWAY`` (home attacks left to right in every period);
   socceraction's ``HOME_AWAY`` mirrors every second-period coordinate.
"""

import logging
import warnings
from collections.abc import Callable
from typing import Any

import pandas as pd
from kloppy.domain import (
    BodyPart,
    CardType,
    CarryEvent,
    ClearanceEvent,
    CustomCoordinateSystem,
    Dimension,
    DuelEvent,
    DuelResult,
    DuelType,
    Event,
    EventDataset,
    EventType,
    FoulCommittedEvent,
    GoalkeeperActionType,
    GoalkeeperEvent,
    InterceptionEvent,
    InterceptionResult,
    MetricPitchDimensions,
    Orientation,
    Origin,
    PassEvent,
    PassResult,
    PassType,
    Provider,
    SetPieceType,
    ShotEvent,
    ShotResult,
    TakeOnEvent,
    TakeOnResult,
    VerticalOrientation,
)

from . import config
from .base import _add_dribbles, _fix_clearances

logger = logging.getLogger(__name__)

COLUMNS = [
    "game_id",
    "original_event_id",
    "action_id",
    "period_id",
    "time_seconds",
    "team_id",
    "player_id",
    "start_x",
    "start_y",
    "end_x",
    "end_y",
    "type_id",
    "result_id",
    "bodypart_id",
]
_ID_COLUMNS = ["game_id", "original_event_id", "team_id", "player_id"]
_DTYPES: dict[str, Any] = {
    **dict.fromkeys(_ID_COLUMNS, object),
    **dict.fromkeys(["action_id", "period_id", "type_id", "result_id", "bodypart_id"], "int64"),
    **dict.fromkeys(["time_seconds", "start_x", "start_y", "end_x", "end_y"], "float64"),
}
_VALIDATED_PROVIDERS = {Provider.STATSBOMB}

Names = tuple[str, str, str]  # SPADL (type, result, bodypart) names


def from_kloppy(dataset: EventDataset, game_id: str | int | None = None) -> pd.DataFrame:
    """Convert a kloppy event dataset to SPADL actions.

    Args:
        dataset: A kloppy ``EventDataset``, e.g. from ``kloppy.statsbomb.load``.
        game_id: Value for the ``game_id`` column. Defaults to ``dataset.metadata.game_id``.

    Returns:
        One row per SPADL action with socceraction's columns and IDs, in metres
        (105 x 68, origin bottom-left), the home team attacking left to right.
    """
    if not isinstance(dataset, EventDataset):
        raise TypeError(f"expected a kloppy EventDataset, got {type(dataset).__name__}")
    provider = dataset.metadata.provider
    _warn_if_unvalidated(provider, stacklevel=3)
    if game_id is None:
        game_id = dataset.metadata.game_id

    spadl_dataset = dataset.transform(  # type: ignore[no-untyped-call]  # kloppy: untyped *args
        to_orientation=Orientation.STATIC_HOME_AWAY,
        to_coordinate_system=_spadl_coordinate_system(
            pitch_length=dataset.metadata.coordinate_system.pitch_length,
            pitch_width=dataset.metadata.coordinate_system.pitch_width,
        ),
    )
    rows = [_to_row(event, game_id) for event in spadl_dataset.events]
    actions = _rows_to_frame(rows)

    actions = actions.sort_values(
        ["game_id", "period_id", "time_seconds"], kind="mergesort"
    ).reset_index(drop=True)
    actions = actions[actions.type_id != config.actiontypes.index("non_action")].copy()
    actions = _fix_clearances(actions)
    actions["action_id"] = range(len(actions))
    actions = _add_dribbles(actions)

    actions = actions[COLUMNS].astype(_DTYPES)
    logger.debug(
        "converted %d events to %d SPADL actions",
        len(rows),
        len(actions),
        extra={"game_id": game_id, "provider": str(provider)},
    )
    return actions


def _rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    columns = [c for c in COLUMNS if c != "action_id"]
    # object ID columns behave as on pandas 2 (see base._add_dribbles); float coordinates even
    # when every value is a whole number, so a clearance can take a fractional end.
    dtypes = {c: t for c, t in _DTYPES.items() if c in columns and t != "int64"}
    return pd.DataFrame(rows, columns=columns).astype(dtypes)


def _warn_if_unvalidated(provider: Provider, stacklevel: int) -> None:
    if provider not in _VALIDATED_PROVIDERS:
        warnings.warn(
            f"Converting {provider} data has not been validated against socceraction; "
            "the result may be incorrect or incomplete.",
            UserWarning,
            stacklevel=stacklevel,
        )


def _spadl_coordinate_system(
    pitch_length: float | None, pitch_width: float | None
) -> CustomCoordinateSystem:
    return CustomCoordinateSystem(
        origin=Origin.BOTTOM_LEFT,
        vertical_orientation=VerticalOrientation.BOTTOM_TO_TOP,
        pitch_dimensions=MetricPitchDimensions(
            x_dim=Dimension(0, config.field_length),
            y_dim=Dimension(0, config.field_width),
            pitch_length=pitch_length,
            pitch_width=pitch_width,
            standardized=True,
        ),
    )


def _to_row(event: Event, game_id: str | int | None) -> dict[str, Any]:
    end_x, end_y = _end_location(event)
    type_name, result_name, bodypart_name = _parse_event(event)
    return {
        "game_id": game_id,
        "original_event_id": event.event_id,
        "period_id": event.period.id,
        "time_seconds": event.timestamp.total_seconds(),
        "team_id": event.team.team_id if event.team else None,
        "player_id": event.player.player_id if event.player else None,
        "start_x": event.coordinates.x if event.coordinates else None,
        "start_y": event.coordinates.y if event.coordinates else None,
        "end_x": end_x,
        "end_y": end_y,
        "type_id": config.actiontypes.index(type_name),
        "result_id": config.results.index(result_name),
        "bodypart_id": config.bodyparts.index(bodypart_name),
    }


def _end_location(event: Event) -> tuple[float | None, float | None]:
    """Pass → receiver, carry → end, shot → result coordinates; otherwise the start."""
    if isinstance(event, PassEvent):
        if event.receiver_coordinates:
            return event.receiver_coordinates.x, event.receiver_coordinates.y
    elif isinstance(event, CarryEvent):
        if event.end_coordinates:
            return event.end_coordinates.x, event.end_coordinates.y
    elif isinstance(event, ShotEvent) and event.result_coordinates:
        return event.result_coordinates.x, event.result_coordinates.y
    if event.coordinates:
        return event.coordinates.x, event.coordinates.y
    return None, None


def _parse_event(event: Event) -> Names:
    parser = _PARSERS.get(event.event_type, _parse_non_action)
    return parser(event)


def _qualifiers(event: Event) -> list[Any]:
    qualifiers = getattr(event, "qualifiers", None)  # defined on the event subclasses
    if qualifiers:
        return [q.value for q in qualifiers]
    return []


def _parse_bodypart(qualifiers: list[Any], default: str = "foot") -> str:
    if BodyPart.HEAD in qualifiers:
        return "head"
    if BodyPart.RIGHT_FOOT in qualifiers:
        return "foot_right"
    if BodyPart.LEFT_FOOT in qualifiers:
        return "foot_left"
    if BodyPart.CHEST in qualifiers or BodyPart.OTHER in qualifiers:
        return "other"
    if BodyPart.HEAD_OTHER in qualifiers:
        return "head/other"
    return default


def _parse_non_action(event: Event) -> Names:
    return "non_action", "success", "foot"


_CROSSED = (PassType.CHIPPED_PASS, PassType.CROSS, PassType.HIGH_PASS, PassType.LONG_BALL)


def _parse_pass(event: PassEvent) -> Names:
    qualifiers = _qualifiers(event)
    b = _parse_bodypart(qualifiers)
    crossed = any(t in qualifiers for t in _CROSSED)

    if SetPieceType.FREE_KICK in qualifiers:
        a = "freekick_crossed" if crossed else "freekick_short"
    elif SetPieceType.CORNER_KICK in qualifiers:
        a = "corner_crossed" if crossed else "corner_short"
    elif SetPieceType.GOAL_KICK in qualifiers:
        a = "goalkick"
    elif SetPieceType.THROW_IN in qualifiers:
        a = "throw_in"
        b = "other"
    elif PassType.CROSS in qualifiers:
        a = "cross"
    else:
        a = "pass"

    if BodyPart.KEEPER_ARM in qualifiers:
        b = "other"

    if event.result in (PassResult.INCOMPLETE, PassResult.OUT):
        r = "fail"
    elif event.result == PassResult.OFFSIDE:
        r = "offside"
    elif event.result == PassResult.COMPLETE:
        r = "success"
    else:  # interrupted passes are discarded
        a, r = "non_action", "success"
    return a, r, b


def _parse_shot(event: ShotEvent) -> Names:
    qualifiers = _qualifiers(event)
    b = _parse_bodypart(qualifiers)

    if SetPieceType.FREE_KICK in qualifiers:
        a = "shot_freekick"
    elif SetPieceType.PENALTY in qualifiers:
        a = "shot_penalty"
    else:
        a = "shot"

    if event.result == ShotResult.GOAL:
        r = "success"
    elif event.result == ShotResult.OWN_GOAL:
        a, r = "bad_touch", "owngoal"
    else:
        r = "fail"
    return a, r, b


def _parse_take_on(event: TakeOnEvent) -> Names:
    r = "success" if event.result == TakeOnResult.COMPLETE else "fail"
    return "take_on", r, "foot"


def _parse_carry(event: CarryEvent) -> Names:
    return "dribble", "success", "foot"


def _parse_interception(event: InterceptionEvent) -> Names:
    b = _parse_bodypart(_qualifiers(event), default="foot")
    r = "fail" if event.result in (InterceptionResult.LOST, InterceptionResult.OUT) else "success"
    return "interception", r, b


def _parse_foul(event: FoulCommittedEvent) -> Names:
    qualifiers = _qualifiers(event)
    if CardType.FIRST_YELLOW in qualifiers:
        r = "yellow_card"
    elif CardType.SECOND_YELLOW in qualifiers or CardType.RED in qualifiers:
        r = "red_card"
    else:
        r = "fail"
    return "foul", r, "foot"


def _parse_duel(event: DuelEvent) -> Names:
    qualifiers = _qualifiers(event)
    ground = DuelType.GROUND in qualifiers and DuelType.LOOSE_BALL not in qualifiers
    a = "tackle" if ground else "non_action"
    r = "fail" if event.result == DuelResult.LOST else "success"
    return a, r, "foot"


def _parse_clearance(event: ClearanceEvent) -> Names:
    return "clearance", "success", _parse_bodypart(_qualifiers(event))


def _parse_miscontrol(event: Event) -> Names:
    return "bad_touch", "fail", "foot"


def _parse_goalkeeper(event: GoalkeeperEvent) -> Names:
    qualifiers = _qualifiers(event)
    b = _parse_bodypart(qualifiers, default="other")
    a = "non_action"
    # Later checks override earlier ones, as in socceraction.
    if GoalkeeperActionType.SAVE in qualifiers:
        a = "keeper_save"
    if GoalkeeperActionType.CLAIM in qualifiers or GoalkeeperActionType.SMOTHER in qualifiers:
        a = "keeper_claim"
    if GoalkeeperActionType.PUNCH in qualifiers:
        a = "keeper_punch"
    if GoalkeeperActionType.PICK_UP in qualifiers:
        a = "keeper_pick_up"
    return a, "success", b


_PARSERS: dict[EventType, Callable[[Any], Names]] = {
    EventType.PASS: _parse_pass,
    EventType.SHOT: _parse_shot,
    EventType.TAKE_ON: _parse_take_on,
    EventType.CARRY: _parse_carry,
    EventType.FOUL_COMMITTED: _parse_foul,
    EventType.DUEL: _parse_duel,
    EventType.CLEARANCE: _parse_clearance,
    EventType.MISCONTROL: _parse_miscontrol,
    EventType.GOALKEEPER: _parse_goalkeeper,
    EventType.INTERCEPTION: _parse_interception,
}
