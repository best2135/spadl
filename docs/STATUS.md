# Status

_Update at the end of every session._

## Current milestone
**v0.1: kloppy → SPADL converter** (`docs/DESIGN.md` §3)

## Done
- 2026-10-20: Planned the project; bootstrapped docs (README, CONTRIBUTING, CLAUDE.md, DESIGN, API, ADRs, LICENSE, NOTICE).
- 2026-10-20: Research 001 on socceraction's direct StatsBomb converter. Found 3 likely upstream bugs, reported as socceraction#952 (fidelity) and #953 (`not_headed_shot`, asked as a question).
- 2026-10-20: Research 002: socceraction's kloppy path breaks on kloppy ≥ 3.17 (fix: `CustomCoordinateSystem`) and mirrors second halves (wrong orientation, `HOME_AWAY` vs `STATIC_HOME_AWAY`). With both patches, kloppy 3.16 and 3.19 give identical output on match 7584.
- 2026-10-20: Started a Go implementation (branch `feat/001-spadl-statsbomb`, not merged), then switched to **all Python with kloppy** (ADR 0005): socceraction is unmaintained, kloppy is maintained and already loads 14 providers. The Go branch is kept for reference only.
- 2026-10-20: Spec 001 rewritten for Python + kloppy (draft): `from_kloppy`, CLI, golden harness vs the patched reference; minimum kloppy 3.17.
- 2026-10-20: Research 002 reviewed and spec 001 approved (recommended decisions). PR 1 on `feat/001-spadl-kloppy`: `pyproject.toml` (uv, hatchling), SPADL constants, tests, CI (Python 3.10/3.13 × kloppy 3.17.0/latest). Verified locally on 3.13 + kloppy 3.19.1 and 3.10 + kloppy 3.17.0; CI hasn't run (no remote yet).
- 2026-10-20: PR 2: `spadl.from_kloppy` and `add_names` (port of socceraction's kloppy converter + the two fixes), 99 new tests on synthetic kloppy events. Found and fixed: pandas 3's `str` dtype breaks socceraction's dribble step (ID columns kept as `object`). Passes on 3.13 + kloppy 3.19.1 and 3.10 + kloppy 3.17.0, warnings as errors.
- 2026-10-20: PR 3: golden harness. `from_kloppy` equals the patched socceraction reference on 5 matches (incl. extra time, penalties, high fidelity) on kloppy 3.17.0 and 3.19.1: ints exact, floats ±1e-9. No out-of-pitch coordinates.
- Maintainer authorised the agent to merge its own PRs locally (2026-10-20); never pushes or tags.

## Next
1. Spec 001 PR 4: CLI (`spadlstream convert`).

## Blockers
- Rename GitHub repo `best2135/spadl` → `spadlstream` and add it as `origin`.

## Open questions
- kloppy: `statsbomb.load` with file paths leaves streams unclosed (`ResourceWarning`). Worth an upstream issue (maintainer to file or approve).
- Bug C (`not_headed_shot`) compatibility: decide after socceraction#953 gets an answer, or by v0.1 release.
- Upstream PR for #952: fix + tests ready (patch in the session scratchpad, regenerable from the issue); open only if a maintainer responds.
