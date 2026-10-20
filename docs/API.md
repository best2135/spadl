# API

All public interfaces. Only v0.1 is fully specified; later sections are sketches finalized in their milestone's spec. Everything is versioned (NFR-12).

## 1. Python library (v0.1, spec 001)
```python
from kloppy import statsbomb
from spadlstream import spadl

dataset = statsbomb.load(event_data="events/7584.json", lineup_data="lineups/7584.json")
actions = spadl.from_kloppy(dataset, game_id=7584)  # pandas DataFrame
```
- Columns and type/result/bodypart IDs identical to socceraction's SPADL (`game_id, original_event_id, action_id, period_id, time_seconds, team_id, player_id, start_x, start_y, end_x, end_y, type_id, result_id, bodypart_id`), so existing VAEP/xT code works unchanged. Team, player and event IDs keep kloppy's types (strings for StatsBomb); dtypes in spec 001.
- `spadl.actiontypes`, `spadl.results`, `spadl.bodyparts`: name lists in ID order; `spadl.add_names(actions)` adds `*_name` columns.
- Streaming (v0.2, spec 002): `conv = spadl.StreamingConverter(dataset.metadata, game_id=...)`; `conv.push(event)` and `conv.close()` return finished `spadl.StreamedAction`s (SPADL fields + stable `key`, no `action_id`); `spadl.to_frame(actions)` equals `from_kloppy`.

## 2. CLI
```
spadlstream convert --provider statsbomb --events FILE --lineups FILE
                    [--game-id ID] [--format csv|json] [--out FILE]  # v0.1
spadlstream replay  --provider statsbomb --events FILE --lineups FILE --game-id ID
                    [--speed 1|10|max] [--start PERIOD:MM:SS] [--nats URL]  # v0.2
spadlstream consume --match ID [--from-start] [--nats URL]          # v0.2
spadlstream serve   [--nats URL] [--model FILE]                     # v0.3: xT + match-state processors
spadlstream --version
```
`--nats` defaults to `$SPADLSTREAM_NATS` or `nats://localhost:4222`; game IDs on NATS must match `[A-Za-z0-9_-]+`. `replay` resumes after the last stored action of that game ID; `consume` prints one JSON payload per line until Ctrl-C. Exit codes: 0 ok, 1 runtime error (incl. NATS unreachable), 2 usage error. Logs to stderr, data to stdout unless `--out`. `--game-id` becomes an integer when it is all digits. JSON is an array of records with `null` for missing values.

## 3. Event stream: NATS (v0.2)
| Subject | Payload |
|---|---|
| `spadl.v1.match.<game_id>.action` | `{key, provider, revision, action}` |
| `spadl.v1.match.<game_id>.correction` | `{key, op: upsert\|delete, revision, action?}` |
| `spadl.v1.match.<game_id>.xt` | `{key, revision, model, xt}` (`xt` null where not rated); stream `INSIGHTS` |
| `spadl.v1.match.<game_id>.state` | match-state snapshot (as `MATCH_STATE`); stream `INSIGHTS` |

Stream `ACTIONS` (file storage, 6 h dedup window). Headers: `Nats-Msg-Id: <game_id>:<key>:<revision>`, `Spadl-Schema: v1`. `action` uses SPADL names (`"type": "pass"`), not IDs; positional `action_id` is not sent.

KV buckets (spec 005): `MATCHES` (`<game_id>` → `{schema, game_id, provider, home_team_id, away_team_id, teams}`, written by `replay`), `MATCH_STATE` (`<game_id>` → `{schema, game_id, seq, actions, score, shots, xt, timeline}`, written by the match-state processor).

**Stable keys** (spec 002): `<provider>:<event_id>`; synthetic dribbles `<provider>:<prev_event_id>><next_event_id>#dribble`.

## 4. HTTP / WebSocket (v0.4, sketch)
`GET /v1/matches`, `GET /v1/matches/{id}/state`, `GET /v1/matches/{id}/actions`, `WS /v1/live/{id}`, `/healthz`, `/metrics`. Errors: `{"error": {"code", "message"}}`. Optional `Authorization: Bearer <key>`.

## 5. Live client (v0.5, sketch)
```python
c = spadlstream.Client("nats://localhost:4222")
df = c.actions(game_id=7584)  # DataFrame, socceraction columns
for msg in c.live(game_id=7584):
    ...
```

## 6. Model files (v0.3, spec 004)
`xt_grid.json`: `{"version": "xt-1", "l", "w", "grid", "trained_on", "metrics", "spadlstream"}` plus `xt_model_card.md`. `grid` is `w` rows of `l` values, row 0 at the top (high y), for actions attacking left to right. spadlstream ships one (`spadlstream/models/data/`, StatsBomb attribution in `NOTICE`).

```python
from spadlstream import spadl
from spadlstream.models import xt

model = xt.load()  # shipped grid (or xt.load(path))
ltr = spadl.play_left_to_right(actions, home_team_id="782")
values = xt.rate(model, ltr)  # NaN except successful pass/cross/dribble
```
```
spadlstream train-xt --train COMP/SEASON [--train ...] --heldout COMP/SEASON [--out DIR]
                     [--current FILE] [--min-skill 0.0] [--margin 0.005] [--refit-with-heldout] [--jobs N]
```
Exit 3 when the gate rejects the model (nothing written).
