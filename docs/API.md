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
spadlstream serve   [--config FILE] [--nats nats://localhost:4222]  # v0.2
spadlstream replay  --provider statsbomb --events FILE [--speed 1|10|max]  # v0.2
spadlstream consume --match ID [--from-start]                       # v0.2
spadlstream --version
```
Exit codes: 0 ok, 1 runtime error, 2 usage error. Logs to stderr, data to stdout unless `--out`. `--game-id` becomes an integer when it is all digits. JSON is an array of records with `null` for missing values.

## 3. Event stream: NATS (v0.2)
| Subject | Payload |
|---|---|
| `spadl.v1.match.<game_id>.action` | `{key, provider, revision, action}` |
| `spadl.v1.match.<game_id>.correction` | `{key, op: upsert\|delete, revision, action?}` |
| `spadl.v1.match.<game_id>.xt` / `.state` | xT value per key / match state snapshot |

Headers: `Nats-Msg-Id: <provider>:<event_id>:<revision>`, `Spadl-Schema: v1`. `action` uses SPADL names (`"type": "pass"`), not IDs; positional `action_id` is not sent.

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

## 6. Model files (v0.3, sketch)
`xt_grid.json`: `{"version", "l", "w", "grid", "trained_on"}` plus a Markdown model card.
