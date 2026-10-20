"""Command-line interface (specs 001 and 003, ``docs/API.md`` §2).

Exit codes: 0 ok, 1 runtime error, 2 usage error. Data goes to stdout unless ``--out``;
logs and errors go to stderr.
"""

import argparse
import asyncio
import contextlib
import json
import logging
import os
import signal
import sys
from pathlib import Path

import pandas as pd
from kloppy import statsbomb
from kloppy.domain import EventDataset

from . import __version__, stream
from .processors import match_metadata
from .spadl import from_kloppy, stream_dataset

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """Run the CLI with ``argv`` (default: ``sys.argv[1:]``) and return the exit code."""
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("spadlstream").setLevel(logging.INFO)
    if args.command == "convert":
        return _convert(args)
    if args.command == "train-xt":
        return _train_xt(args, argv)
    try:
        commands = {"replay": _replay, "consume": _consume, "serve": _serve}
        return asyncio.run(commands[args.command](args))
    except KeyboardInterrupt:
        return 0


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

    nats_url = os.environ.get("SPADLSTREAM_NATS", stream.DEFAULT_URL)
    replay = commands.add_parser("replay", help="publish a stored match to NATS in match time")
    replay.add_argument("--provider", required=True, choices=["statsbomb"])
    replay.add_argument("--events", required=True, type=Path, help="provider event file")
    replay.add_argument("--lineups", required=True, type=Path, help="lineup file")
    replay.add_argument("--game-id", required=True, type=_subject_token, help="match ID on NATS")
    replay.add_argument(
        "--speed", type=_speed, default=None, help="1, 10, any factor, or max (default: max)"
    )
    replay.add_argument("--start", type=_match_time, help="skip to PERIOD:MM:SS")
    replay.add_argument("--nats", default=nats_url, help=f"server URL (default: {nats_url})")

    consume = commands.add_parser("consume", help="print a match's actions as JSON lines")
    consume.add_argument("--match", required=True, type=_subject_token, help="match ID on NATS")
    consume.add_argument("--from-start", action="store_true", help="include earlier actions")
    consume.add_argument("--nats", default=nats_url, help=f"server URL (default: {nats_url})")

    serve = commands.add_parser("serve", help="run the xT and match-state processors")
    serve.add_argument("--nats", default=nats_url, help=f"server URL (default: {nats_url})")
    serve.add_argument("--model", type=Path, help="xT model file (default: the shipped grid)")

    train = commands.add_parser("train-xt", help="train and gate an xT model on StatsBomb data")
    train.add_argument(
        "--train",
        action="append",
        required=True,
        type=_competition,
        metavar="COMP/SEASON",
        help="training competition (repeatable), e.g. 43/3",
    )
    train.add_argument("--heldout", required=True, type=_competition, metavar="COMP/SEASON")
    train.add_argument("--out", type=Path, default=Path("."), help="output directory")
    train.add_argument("--current", type=Path, help="current model file to compare against")
    train.add_argument("--min-skill", type=float, default=0.0)
    train.add_argument("--margin", type=float, default=0.005)
    train.add_argument(
        "--refit-with-heldout",
        action="store_true",
        help="after passing the gate, refit on training + held-out data",
    )
    train.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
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


async def _replay(args: argparse.Namespace) -> int:
    try:
        dataset = _load_statsbomb(args.events, args.lineups)
        game_id = _game_id(args.game_id)
        nc = await _connect(args.nats)
        try:
            result = await stream.replay(
                nc.jetstream(),
                stream_dataset(dataset, game_id=game_id),
                game_id=args.game_id,
                provider=args.provider,
                speed=args.speed,
                start=args.start,
                metadata=match_metadata(dataset.metadata, args.game_id, args.provider),
            )
        finally:
            await nc.close()
    except Exception as e:  # CLI boundary
        logger.debug("replay failed", exc_info=True)
        print(f"spadlstream: error: {e}", file=sys.stderr)
        return 1
    logger.info(
        "replay done game_id=%s published=%d duplicates=%d skipped=%d",
        args.game_id,
        result.published,
        result.duplicates,
        result.skipped,
    )
    return 0


async def _consume(args: argparse.Namespace) -> int:
    try:
        nc = await _connect(args.nats)
    except Exception as e:
        print(f"spadlstream: error: {e}", file=sys.stderr)
        return 1
    payloads = stream.messages(nc.jetstream(), args.match, args.from_start)
    try:
        async with contextlib.aclosing(payloads):
            async for payload in payloads:
                sys.stdout.write(payload.decode() + "\n")
                sys.stdout.flush()
    except BrokenPipeError:
        _silence_stdout()
        return 1
    finally:
        await nc.close()
    return 0


async def _serve(args: argparse.Namespace) -> int:
    from . import processors
    from .models import xt

    try:
        model = xt.load(args.model)
        nc = await _connect(args.nats)
    except Exception as e:  # CLI boundary
        print(f"spadlstream: error: {e}", file=sys.stderr)
        return 1
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    try:
        js = nc.jetstream()
        procs = processors.Processors(js, model)
        await procs.setup()
        logger.info("serving: xT model %s, NATS %s", model.version, args.nats)
        await asyncio.gather(
            processors.consume(js, "xt", procs.handle_xt, stop),
            processors.consume(js, "state", procs.handle_state, stop, in_order=True),
        )
    finally:
        await nc.close()
    return 0


async def _connect(url: str) -> stream.Client:
    try:
        return await stream.connect(url)
    except (asyncio.TimeoutError, TimeoutError, OSError) as e:  # distinct types before 3.11
        raise RuntimeError(f"cannot reach NATS at {url}") from e


def _train_xt(args: argparse.Namespace, argv: list[str] | None) -> int:
    from .models import training, xt  # numpy-heavy; only needed here

    try:
        current = xt.load(args.current) if args.current else None
        result = training.train(
            args.train,
            args.heldout,
            current=current,
            min_skill=args.min_skill,
            margin=args.margin,
            refit_with_heldout=args.refit_with_heldout,
            jobs=args.jobs,
        )
    except Exception as e:  # CLI boundary
        logger.debug("train-xt failed", exc_info=True)
        print(f"spadlstream: error: {e}", file=sys.stderr)
        return 1
    if not result.passed:
        print(f"spadlstream: gate failed: {result.reason}; nothing written", file=sys.stderr)
        return 3
    args.out.mkdir(parents=True, exist_ok=True)
    command = "spadlstream " + " ".join(sys.argv[1:] if argv is None else argv)
    xt.save(result.model, args.out / "xt_grid.json", spadlstream=__version__)
    (args.out / "xt_model_card.md").write_text(
        training.model_card(result.model, command), encoding="utf-8"
    )
    logger.info("gate passed (%s); wrote %s", result.reason, args.out / "xt_grid.json")
    return 0


def _competition(value: str) -> str:
    parts = value.split("/")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise argparse.ArgumentTypeError(f"expected COMPETITION_ID/SEASON_ID, got {value!r}")
    return value


def _subject_token(value: str) -> str:
    try:
        stream.subject(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e
    return value


def _speed(value: str) -> float | None:
    if value == "max":
        return None
    try:
        speed = float(value)
    except ValueError:
        speed = 0.0
    if not speed > 0:
        raise argparse.ArgumentTypeError(f"expected a positive number or 'max', got {value!r}")
    return speed


def _match_time(value: str) -> tuple[int, float]:
    try:
        period, minutes, seconds = (int(part) for part in value.split(":"))
    except ValueError:
        period, minutes, seconds = 0, 0, -1
    if period < 1 or minutes < 0 or not 0 <= seconds < 60:
        raise argparse.ArgumentTypeError(f"expected PERIOD:MM:SS, got {value!r}")
    return period, minutes * 60.0 + seconds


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
