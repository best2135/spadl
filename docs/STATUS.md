# Status

_Update at the end of every session._

## Current milestone
**v0.1** code complete (release pending). **v0.2** code complete. **v0.3: xT + match state** code complete (`docs/DESIGN.md` §3)

## Done
- 2026-10-20: Planned the project; bootstrapped docs (README, CONTRIBUTING, CLAUDE.md, DESIGN, API, ADRs, LICENSE, NOTICE).
- 2026-10-20: Research 001 on socceraction's direct StatsBomb converter. Found 3 likely upstream bugs, reported as socceraction#952 (fidelity) and #953 (`not_headed_shot`, asked as a question).
- 2026-10-20: Research 002: socceraction's kloppy path breaks on kloppy ≥ 3.17 (fix: `CustomCoordinateSystem`) and mirrors second halves (wrong orientation, `HOME_AWAY` vs `STATIC_HOME_AWAY`). With both patches, kloppy 3.16 and 3.19 give identical output on match 7584.
- 2026-10-20: Started a Go implementation (branch `feat/001-spadl-statsbomb`, not merged), then switched to **all Python with kloppy** (ADR 0005): socceraction is unmaintained, kloppy is maintained and already loads 14 providers. The Go branch is kept for reference only.
- 2026-10-20: Spec 001 rewritten for Python + kloppy (draft): `from_kloppy`, CLI, golden harness vs the patched reference; minimum kloppy 3.17.
- 2026-10-20: Research 002 reviewed and spec 001 approved (recommended decisions). PR 1 on `feat/001-spadl-kloppy`: `pyproject.toml` (uv, hatchling), SPADL constants, tests, CI (Python 3.10/3.13 × kloppy 3.17.0/latest). Verified locally on 3.13 + kloppy 3.19.1 and 3.10 + kloppy 3.17.0; CI hasn't run (no remote yet).
- 2026-10-20: PR 2: `spadl.from_kloppy` and `add_names` (port of socceraction's kloppy converter + the two fixes), 99 new tests on synthetic kloppy events. Found and fixed: pandas 3's `str` dtype breaks socceraction's dribble step (ID columns kept as `object`). Passes on 3.13 + kloppy 3.19.1 and 3.10 + kloppy 3.17.0, warnings as errors.
- 2026-10-20: PR 3: golden harness. `from_kloppy` equals the patched socceraction reference on 5 matches (incl. extra time, penalties, high fidelity) on kloppy 3.17.0 and 3.19.1: ints exact, floats ±1e-9. No out-of-pitch coordinates.
- 2026-10-20: PR 4: `spadlstream convert` (CSV/JSON, stdout or `--out`, exit codes 0/1/2) and `--version`; end-to-end test on match 7584. **v0.1 code complete**; 129 tests.
- 2026-10-20: Pushed `main` to `origin`; first CI run green (5 jobs: lint + Python 3.10/3.13 × kloppy 3.17.0/3.19.1, 129 tests incl. golden). Spec 001 implemented.
- 2026-10-20: Research 003 (streaming + NATS, verified on nats-server 2.15.1 / nats-py 2.16.0): kloppy order == batch order on all golden matches; batch links a period's last clearance to the next period (3869685); JetStream dedup window defaults to 120 s. Spec 002 drafted.
- 2026-10-20: Spec 002 approved and implemented: `spadl.StreamingConverter` / `StreamedAction` / `to_frame`; streaming output identical to `from_kloppy` on all 5 golden matches (exact). Fixed a batch bug it exposed (int64 `end_x` with all-integer coordinates). 150 tests.
- 2026-10-20: Spec 003 approved and implemented: `compose.yaml` (NATS 2.15.1), `spadlstream.stream` (ACTIONS stream, encode/decode, replay with resume, consume), `spadlstream replay` / `consume`. Integration tests on a real server (CI starts one): full replay decodes to exactly `from_kloppy`; crash + resume gives no duplicates. 193 tests. **v0.2 code complete.**
- 2026-10-20: Research 004 (xT, match state): socceraction's xT reproduced to 1.4e-17 with a vectorised solve (0.7 ms vs 0.5 s); out-of-sample Brier skill ≈ +3 % between World Cups, grids correlate 0.98; SPADL score == official score on 128/128 matches; interpolated xT broken on SciPy ≥ 1.14; messages lack the home team.
- 2026-10-20: Maintainer decided to ship a trained xT grid (with StatsBomb attribution; agreement not verified). Spec 004 drafted.
- 2026-10-20: Spec 004 approved and implemented: `spadlstream.models.xt` (port of socceraction's xT, equal within 1e-12 on the golden matches), `spadl.play_left_to_right`, `spadlstream train-xt` with evaluation gate and model card. Shipped grid: gate skill +3.6 % on held-out WC 2022, refit on 508 matches (WC 2018/2022, La Liga 2015/16), reproducible from its card. 223 tests.
- 2026-10-20: Spec 005 approved and implemented: `MATCHES` metadata written by `replay`; xT and match-state processors (`spadlstream serve`) publishing to `INSIGHTS` and `MATCH_STATE`. Live xT == batch xT for every action of 7584; state == batch and the official 3–2; a crash between KV write and ack recovers exactly. 234 tests. **v0.3 code complete.**
- 2026-10-21: Research 005 (API, dashboard, compose demo; prototype with Starlette + uvicorn inside `serve`): publish → WebSocket p99 17–26 ms (NFR-3 holds); gapless join = subscribe, then read `MATCH_STATE`; a static SVG dashboard works with no build step. Found: `.state` snapshots carry the whole timeline (102 MB per match in `INSIGHTS`, no retention limit); kloppy 3.19's wheel bundles 217 MB of provider sample files; idle RSS 86 MB with pandas (NFR-5 says 50); a WebSocket waiting on NATS blocks shutdown (fix verified).
- 2026-10-21: Maintainer approved research 005's recommendations: Starlette, `.state` as a delta, NFR-5 revised (~150 MB idle), the 2022 final (3869685) as the demo match, API tests in CI + a manual browser check per release.
- 2026-10-21: Fix: processor speed (scalar xT lookup, no timeline deep copy): 340 → ~500 actions/s, outputs unchanged. 235 tests.
- Maintainer authorised the agent (2026-10-20) to merge its own PRs and push `main` (private repo); no tags or releases.

## Next
1. v0.1 release: PyPI publishing workflow (chore), README/STATUS, tag `v0.1.0` (maintainer).
2. v0.4: spec 006 (API, dashboard, compose demo) drafted; awaiting maintainer approval, then build it.

## Blockers
- None. `origin` = `https://github.com/best2135/spadl.git` (added 2026-10-20, still empty). Optional: rename the repo to `spadlstream`.

## Open questions
- Match-state processor ≈ 500 actions/s after the 2026-10-21 speed fix (was 340), bound by ~5 NATS round trips per action; per-match parallelism if backlogs matter. Dev servers accumulate test matches: `docker compose down -v` clears them.
- Throughput vs NFR-4 (50k actions/s): conversion ≈ 20k/s, `replay --speed max` ≈ 2.5k/s (one ack per publish). Needs pipelined publishing and profiling; not blocking.
- kloppy 3.19 wheel includes `kloppy/tests/files` (217 MB of provider samples; 3.18 was 0.3 MB): reported as PySport/kloppy#642, fix PR #643 (wheel 28.7 MB → 240 kB). Until released, images must delete it (NFR-11).
- kloppy: `statsbomb.load` with file paths leaves streams unclosed (`ResourceWarning`). Worth an upstream issue (maintainer to file or approve).
- Bug C (`not_headed_shot`) compatibility: decide after socceraction#953 gets an answer, or by v0.1 release.
- Upstream PR for #952: fix + tests ready (patch in the session scratchpad, regenerable from the issue); open only if a maintainer responds.
