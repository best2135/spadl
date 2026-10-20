# API

All public interfaces. Only v0.1 is fully specified; later sections are sketches finalized in their milestone's spec. Everything is versioned (NFR-12).

## 1. Go library (v0.1)
Module `github.com/best2135/spadlstream`.

```go
package spadl

const PitchLength, PitchWidth = 105.0, 68.0

type ActionType uint8 // ID = index in socceraction config.actiontypes
type Result uint8     // ID = index in config.results
type Bodypart uint8   // ID = index in config.bodyparts
func (t ActionType) String() string
func ParseActionType(s string) (ActionType, error) // same for Result, Bodypart

type Action struct {
    GameID          int64
    OriginalEventID string // "" for synthetic actions
    ActionID        int    // position within the match
    PeriodID        int
    TimeSeconds     float64
    TeamID, PlayerID int64
    StartX, StartY, EndX, EndY float64
    Type     ActionType
    Result   Result
    Bodypart Bodypart
}

func WriteCSV(w io.Writer, actions []Action) error  // socceraction column order
func WriteJSON(w io.Writer, actions []Action) error

package statsbomb

func ReadEvents(r io.Reader, gameID int64) ([]Event, error)
func Convert(events []Event, homeTeamID int64, opts Options) ([]spadl.Action, error)
type Options struct{ XYFidelity, ShotFidelity int } // 0 = infer
```

## 2. CLI
```
spadlstream convert statsbomb --events FILE --home-team ID [--game-id ID]
                              [--format csv|json] [--out FILE]   # v0.1
spadlstream serve   [--config FILE] [--listen 127.0.0.1:8080]   # v0.2
spadlstream replay  --events FILE --home-team ID [--speed 1|10|max]  # v0.2
spadlstream consume --match ID [--from-start]                    # v0.2
spadlstream version
```
Exit codes: 0 ok, 1 runtime error, 2 usage error. Logs to stderr, data to stdout unless `--out`.

## 3. Event stream: NATS (v0.2)
| Subject | Payload |
|---|---|
| `spadl.v1.match.<game_id>.action` | `{key, provider, revision, action}` |
| `spadl.v1.match.<game_id>.correction` | `{key, op: upsert\|delete, revision, action?}` |
| `spadl.v1.match.<game_id>.xt` / `.state` | xT value per key / match state snapshot |

Headers: `Nats-Msg-Id: <provider>:<event_id>:<revision>`, `Spadl-Schema: v1`. `action` uses SPADL names (`"type": "pass"`), not IDs; positional `action_id` is not sent.

**Stable keys:** `<provider>:<event_id>`; inserted interceptions `…#interception`; synthetic dribbles `<provider>:<prev_event_id>><next_event_id>#dribble`.

## 4. HTTP / WebSocket (v0.4, sketch)
`GET /v1/matches`, `GET /v1/matches/{id}/state`, `GET /v1/matches/{id}/actions`, `WS /v1/live/{id}`, `/healthz`, `/metrics`. Errors: `{"error": {"code", "message"}}`. Optional `Authorization: Bearer <key>`.

## 5. Python client (v0.5, sketch)
```python
c = spadlstream.Client("nats://localhost:4222")
df = c.actions(game_id=7584)          # DataFrame, socceraction columns
for msg in c.live(game_id=7584): ...
```

## 6. Model files (v0.3, sketch)
`xt_grid.json`: `{"version", "l", "w", "grid", "trained_on"}` plus a Markdown model card.
