"""Build small synthetic kloppy event datasets for converter tests."""

from datetime import timedelta
from typing import Any

from kloppy.domain import (
    BallState,
    CustomCoordinateSystem,
    DatasetFlag,
    Dimension,
    Event,
    EventDataset,
    EventFactory,
    Ground,
    Metadata,
    MetricPitchDimensions,
    Orientation,
    Origin,
    Period,
    Player,
    Point,
    Provider,
    Team,
    VerticalOrientation,
)

HOME = Team(team_id="home", name="Home", ground=Ground.HOME)
AWAY = Team(team_id="away", name="Away", ground=Ground.AWAY)
HOME.players = [Player(player_id="h1", team=HOME, jersey_no=1), Player("h2", HOME, 2)]
AWAY.players = [Player(player_id="a1", team=AWAY, jersey_no=1)]
H1, H2 = HOME.players
A1 = AWAY.players[0]

PERIODS = [
    Period(id=1, start_timestamp=timedelta(0), end_timestamp=timedelta(minutes=45)),
    Period(id=2, start_timestamp=timedelta(0), end_timestamp=timedelta(minutes=45)),
]

# The SPADL coordinate system itself, so converting a dataset in it changes nothing.
SPADL_COORDINATES = CustomCoordinateSystem(
    origin=Origin.BOTTOM_LEFT,
    vertical_orientation=VerticalOrientation.BOTTOM_TO_TOP,
    pitch_dimensions=MetricPitchDimensions(
        x_dim=Dimension(0, 105),
        y_dim=Dimension(0, 68),
        pitch_length=105,
        pitch_width=68,
        standardized=True,
    ),
)

_factory = EventFactory()
_counter = 0


def event(
    kind: str,
    *,
    period: int = 1,
    seconds: float = 0.0,
    player: Player | None = H1,
    team: Team | None = None,
    at: tuple[float, float] | None = (50.0, 30.0),
    qualifiers: list[Any] | None = None,
    result: Any = None,
    **kwargs: Any,
) -> Event:
    """Return a kloppy event built with ``EventFactory.build_<kind>``."""
    global _counter
    _counter += 1
    if team is None and player is not None:
        team = player.team
    if kind in ("carry", "pressure_event"):  # required in kloppy 3.17, defaulted later
        kwargs.setdefault("end_timestamp", timedelta(seconds=seconds))
    if kind == "carry":
        kwargs.setdefault("end_coordinates", None)
    build = getattr(_factory, f"build_{kind}")
    return build(  # type: ignore[no-any-return]
        event_id=kwargs.pop("event_id", f"e{_counter}"),
        period=PERIODS[period - 1],
        timestamp=timedelta(seconds=seconds),
        team=team,
        player=player,
        coordinates=Point(*at) if at is not None else None,
        ball_owning_team=team,
        ball_state=BallState.ALIVE,
        raw_event=None,
        result=result,
        qualifiers=qualifiers,
        **kwargs,
    )


def dataset(
    events: list[Event],
    *,
    provider: Provider = Provider.STATSBOMB,
    orientation: Orientation = Orientation.STATIC_HOME_AWAY,
    game_id: str | None = None,
) -> EventDataset:
    """Return an event dataset in SPADL coordinates (so only orientation changes apply)."""
    metadata = Metadata(
        teams=[HOME, AWAY],
        periods=PERIODS,
        pitch_dimensions=SPADL_COORDINATES.pitch_dimensions,
        orientation=orientation,
        flags=DatasetFlag(0),
        provider=provider,
        coordinate_system=SPADL_COORDINATES,
        score=None,
        frame_rate=None,
        game_id=game_id,
    )
    return EventDataset(metadata=metadata, records=events)
