"""Event-by-event kloppy → SPADL conversion with the same output as ``from_kloppy`` (spec 002).

Keeps one action of lookahead: an action is finished when the next one arrives (its clearance
end and a dribble after it depend on the next action) or when the match ends. The mapping and
dribble rules are the batch converter's own functions.
"""

import dataclasses
import math
from collections.abc import Iterator
from typing import Any

import pandas as pd
from kloppy.domain import DatasetTransformer, Event, EventDataset, Metadata, Orientation

from . import config
from .base import _dribble, _dribble_mask
from .kloppy import (
    _DTYPES,
    COLUMNS,
    _rows_to_frame,
    _spadl_coordinate_system,
    _to_row,
    _warn_if_unvalidated,
)

_NON_ACTION = config.actiontypes.index("non_action")
_CLEARANCE = config.actiontypes.index("clearance")


@dataclasses.dataclass(frozen=True)
class StreamedAction:
    """A finished SPADL action and its stable key (``action_id`` is positional, so omitted).

    Keys: ``"<provider>:<event_id>"``; synthetic dribbles
    ``"<provider>:<prev_event_id>><next_event_id>#dribble"``. Missing coordinates are ``NaN``.
    """

    key: str
    game_id: str | int | None
    original_event_id: str | None
    period_id: int
    time_seconds: float
    team_id: str | None
    player_id: str | None
    start_x: float
    start_y: float
    end_x: float
    end_y: float
    type_id: int
    result_id: int
    bodypart_id: int


class StreamingConverter:
    """Convert kloppy events one at a time, in delivery order.

    Args:
        metadata: The match's kloppy ``Metadata`` (coordinate system, orientation, provider).
        game_id: Value for ``game_id``. Defaults to ``metadata.game_id``.
    """

    def __init__(self, metadata: Metadata, game_id: str | int | None = None) -> None:
        _warn_if_unvalidated(metadata.provider, stacklevel=3)
        self._game_id = metadata.game_id if game_id is None else game_id
        self._provider = str(metadata.provider.value)
        self._transformer = DatasetTransformer(
            from_coordinate_system=metadata.coordinate_system,
            from_orientation=metadata.orientation,
            to_coordinate_system=_spadl_coordinate_system(
                pitch_length=metadata.coordinate_system.pitch_length,
                pitch_width=metadata.coordinate_system.pitch_width,
            ),
            to_orientation=Orientation.STATIC_HOME_AWAY,
        )
        self._held: StreamedAction | None = None
        self._closed = False

    def push(self, event: Event) -> list[StreamedAction]:
        """Add the next event; return the actions this finishes (0, 1 or 2)."""
        if self._closed:
            raise RuntimeError("push() after close()")
        row = _to_row(self._transformer.transform_event(event), self._game_id)
        if row["type_id"] == _NON_ACTION:
            return []
        action = self._action(f"{self._provider}:{row['original_event_id']}", row)

        prev = self._held
        self._held = action
        if prev is None:
            return []
        if (action.period_id, action.time_seconds) < (prev.period_id, prev.time_seconds):
            raise ValueError(
                f"event {row['original_event_id']} is out of order: "
                f"period {action.period_id} at {action.time_seconds}s comes after "
                f"period {prev.period_id} at {prev.time_seconds}s"
            )
        if prev.type_id == _CLEARANCE:  # as base._fix_clearances
            prev = dataclasses.replace(prev, end_x=action.start_x, end_y=action.start_y)
        finished = [prev]
        if not _missing(prev.team_id) and _dribble_mask(prev, action):
            key = f"{self._provider}:{prev.original_event_id}>{action.original_event_id}#dribble"
            finished.append(
                self._action(key, {**_dribble(prev, action), "original_event_id": None})
            )
        return finished

    def close(self) -> list[StreamedAction]:
        """End of match: return the held action, if any. A clearance keeps its own start."""
        self._closed = True
        held, self._held = self._held, None
        return [] if held is None else [held]

    @staticmethod
    def _action(key: str, row: dict[str, Any]) -> StreamedAction:
        coordinates = {c: _float(row[c]) for c in ("start_x", "start_y", "end_x", "end_y")}
        return StreamedAction(key=key, **{**row, **coordinates})


def to_frame(actions: list[StreamedAction]) -> pd.DataFrame:
    """Streamed actions → the DataFrame ``from_kloppy`` returns (``action_id`` = list position)."""
    frame = _rows_to_frame([dataclasses.asdict(a) for a in actions])
    # Batch dribbles get NaN here (pd.concat fills the missing column), not None.
    event_ids = frame["original_event_id"]
    frame["original_event_id"] = event_ids.where(event_ids.notna(), math.nan)
    frame.insert(COLUMNS.index("action_id"), "action_id", range(len(frame)))
    return frame.astype(_DTYPES)


def _float(value: float | None) -> float:
    return math.nan if value is None else float(value)


def _missing(value: object) -> bool:
    # pandas compares missing IDs as unequal, Python says None == None: keep the batch result.
    return value is None or (isinstance(value, float) and math.isnan(value))


def stream_dataset(
    dataset: EventDataset, game_id: str | int | None = None
) -> Iterator[StreamedAction]:
    """Push every event of ``dataset`` through a ``StreamingConverter``, yielding as it goes."""
    conv = StreamingConverter(dataset.metadata, game_id=game_id)
    for event in dataset.events:
        yield from conv.push(event)
    yield from conv.close()
