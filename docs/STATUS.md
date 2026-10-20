# Status

_Update at the end of every session._

## Current milestone
**v0.1: SPADL in Go** (`docs/DESIGN.md` §3)

## Done
- 2026-10-20: Planned the project; bootstrapped docs (README, CONTRIBUTING, CLAUDE.md, DESIGN, API, ADRs 0001–0004, LICENSE, NOTICE).
- 2026-10-20: Research 001 (`docs/research/001-spadl-statsbomb.md`); spec 001 drafted.

## Next
1. **Maintainer:** review `DESIGN.md`, `API.md`, spec 001. Decide the quirk policy and the golden match set; approve spec 001.
2. Fresh session → branch `feat/001-spadl-statsbomb` → Go module + Makefile + CI → tests from spec → code.

## Blockers
- Rename GitHub repo `best2135/spadl` → `spadlstream`.
- Install Go: `sudo dnf install golang` (`uv` and `gh` already installed).

## Open questions
- Quirk policy for socceraction surprises A–C (research 001).
- Which 4 additional StatsBomb matches form the golden set.
- Whether to report surprises A–C upstream.
