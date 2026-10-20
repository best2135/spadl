"""Command-line interface (spec 001, ``docs/API.md`` §2).

Exit codes: 0 ok, 1 runtime error, 2 usage error. Data goes to stdout unless ``--out``;
logs and errors go to stderr.
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

import pandas as pd
from kloppy import statsbomb
from kloppy.domain import EventDataset

from . import __version__
from .spadl import from_kloppy

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """Run the CLI with ``argv`` (default: ``sys.argv[1:]``) and return the exit code."""
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    return _convert(args)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spadlstream", description="Real-time football analytics with SPADL."
    )
    parser.add_argument("--version", action="version", version=f"spadlstream {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    convert = commands.add_parser("convert", help="convert a match's provider events to SPADL")
    convert.add_argument("--provider", required=True, choices=["statsbomb"])
    convert.add_argument("--events", required=True, type=Path, help="provider event file")
    convert.add_argument(
        "--lineups", required=True, type=Path, help="lineup file (required for StatsBomb)"
    )
    convert.add_argument(
        "--game-id", help="value for the game_id column (an integer if it looks like one)"
    )
    convert.add_argument("--format", choices=["csv", "json"], default="csv")
    convert.add_argument("--out", type=Path, help="output file (default: stdout)")
    return parser


def _convert(args: argparse.Namespace) -> int:
    try:
        dataset = _load_statsbomb(args.events, args.lineups)
        actions = from_kloppy(dataset, game_id=_game_id(args.game_id))
        if args.format == "csv":
            text = actions.to_csv(index=False)
        else:
            # stdlib json writes floats exactly (shortest repr); missing values become null.
            records = [
                {key: None if pd.isna(value) else value for key, value in row.items()}
                for row in actions.astype(object).to_dict("records")
            ]
            text = json.dumps(records) + "\n"
        if args.out is None:
            sys.stdout.write(text)
        else:
            args.out.write_text(text, encoding="utf-8")
    except BrokenPipeError:
        # The reader closed the pipe (e.g. `| head`): stop quietly, as the Python docs advise.
        _silence_stdout()
        return 1
    except Exception as e:  # CLI boundary: report, don't crash with a traceback
        logger.debug("convert failed", exc_info=True)
        print(f"spadlstream: error: {e}", file=sys.stderr)
        return 1
    return 0


def _silence_stdout() -> None:
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, ValueError):  # stdout without a real file descriptor
        pass


def _load_statsbomb(events: Path, lineups: Path) -> EventDataset:
    # Open the files ourselves: given paths, kloppy leaves its streams unclosed.
    with events.open("rb") as event_data, lineups.open("rb") as lineup_data:
        return statsbomb.load(event_data=event_data, lineup_data=lineup_data)


def _game_id(value: str | None) -> str | int | None:
    if value is not None and value.isdigit():
        return int(value)
    return value


if __name__ == "__main__":
    sys.exit(main())
