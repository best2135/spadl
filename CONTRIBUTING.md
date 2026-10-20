# Contributing

spadlstream is built with **spec-anchored, AI-assisted development**: an AI agent (Claude Code) researches, drafts and implements; the maintainer approves every spec and reviews every change; CI enforces tests. The same rules apply to human contributors. See `docs/STATUS.md` for what's in progress.

## Workflow
```
 per milestone   define "shipped" (docs/DESIGN.md §3) → split into small specs

 per spec (1 PR, ~1 session)
   1 RESEARCH  only when touching external code/data: docs/research/NNN-*.md
               (questions, findings with sources, surprises, unknowns)
   2 SPEC      docs/specs/NNN-*.md: what + how + acceptance criteria; approved
   3 TEST      acceptance criteria → failing tests
   4 BUILD     smallest code that passes
   5 VERIFY    CI green + review + author can explain every line
   6 MERGE     spec, docs and STATUS.md updated in the same PR

 ship: tag + release + STATUS.md → next milestone
```

Rules:
1. **Each milestone is a releasable slice.**
2. **Small batches:** one spec ≈ one PR ≈ one session; ~400 changed lines max.
3. **Specs live in the repo and change with the code.** Changing direction: update the spec (or write a superseding ADR) first, then code.
4. **The verifier decides "done":** ruff + mypy + pytest + golden checks, never "looks right".
5. **Protected tests:** acceptance tests from an approved spec change only with maintainer approval.
6. **Stuck rule:** the same failure 3 times in a row → stop and escalate with the trace.
7. **Skip research/spec for tiny tasks** (typos, config).
8. **New docs only for real needs;** prefer a section in an existing doc.

## Development setup
Requires [uv](https://docs.astral.sh/uv/).
```
uv sync                                            # create .venv with dev tools
uv run ruff check && uv run ruff format --check    # lint + format
uv run mypy                                        # type-check src/ (strict)
uv run pytest                                      # tests (incl. golden)
uv run pytest -m "not golden"                      # skip golden tests
docker compose up -d                               # NATS for the integration tests (`-m nats`)
uv run pytest -m training                          # re-train the shipped xT grid (508 matches)
```
Golden tests download 5 StatsBomb open-data matches into `~/.cache/spadlstream` (or `$XDG_CACHE_HOME`) and run the socceraction reference in an isolated environment; the first run takes a couple of minutes, later runs use the cache. They skip when offline.

## Git: GitHub Flow
- `main` is protected and always releasable; CI must pass to merge.
- Branches from `main`: `feat/NNN-name`, `fix/name`, `docs/…`, `chore/…`; short-lived.
- [Conventional Commits](https://www.conventionalcommits.org/), e.g. `feat(statsbomb): convert interception passes`.
- PRs link the issue/spec and say what changed, how it was tested, and what to look at.
- Squash merge. Releases are `vX.Y.Z` tags on `main`, published to PyPI by CI.
- AI agents commit on branches but never push, merge or tag.

## Bugs
1. **Reproduce:** provider, match ID, event ID.
2. **Write a failing test.**
3. **Find the root cause;** no guess-and-patch.
4. **Fix;** the test stays as a regression test.
5. **Explain in the PR** what broke and why.

Tools: `pytest --pdb`, `breakpoint()`, `py-spy dump` for hung processes, `py-spy`/`cProfile` for performance, structured logs, the `nats` CLI.

## Data
Never commit provider data (StatsBomb, Opta, Wyscout) or full-match outputs derived from it. See `NOTICE`.

## Why this workflow
- Google DORA 2025: AI amplifies existing practices; version control and good context matter more as AI code volume grows. <https://dora.dev/ai/capabilities-model/report>
- METR RCT (2025): experienced developers were 19% slower with AI while believing they were faster, so verify objectively. <https://www.infoq.com/news/2025/07/ai-productivity>
- Anthropic, Claude Code best practices: explore → plan → implement → commit. <https://code.claude.com/docs/en/best-practices>
- Böckeler, *Understanding Spec-Driven Development*. <https://www.martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html>
