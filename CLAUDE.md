# CLAUDE.md

Rules for AI agents in this repo. Read this, then `docs/STATUS.md`, at the start of every session.

## Project
`spadlstream`: real-time football analytics. Provider feeds → SPADL → NATS JetStream → xT/match state → live dashboard. All Python; provider data is loaded with kloppy (ADR 0005).

| Need | Read |
|---|---|
| Where we are, what's next | `docs/STATUS.md` |
| Requirements (FR/NFR IDs), architecture, roadmap | `docs/DESIGN.md` |
| Public interfaces | `docs/API.md` |
| Decisions (don't contradict; supersede with a new ADR) | `docs/adr/` |
| Workflow, git, bug process | `CONTRIBUTING.md` |
| Feature being built | `docs/specs/NNN-*.md` (+ `docs/research/NNN-*.md`) |

## Rules
- **Research → spec → code.** No feature code without an approved spec. Tiny fixes exempt.
- **Verify, don't recall.** Check real sources (installed package source, upstream code, official docs) before using an API or format. Never invent names, IDs or signatures; list what you couldn't verify as an open question.
- **Done = the verifier passes** (the commands below, incl. golden tests). Run it and show the output; never claim it.
- **Stuck rule:** same failure 3 times → stop and report the trace.
- **Protected tests:** don't weaken or change approved acceptance tests without approval.
- **Bugs:** failing test first, then root-cause fix.
- **Small PRs** (~400 lines). Keep spec, docs and `STATUS.md` true in the same change.
- **Git:** branch `feat/NNN-name` / `fix/name`, Conventional Commits. **Never push, merge or tag.**
- **Provider data:** never commit it or full-match outputs derived from it (`NOTICE`).
- **Docs:** don't add new doc files without need; extend existing ones.

## Conventions
- Python ≥ 3.10, src layout (`src/spadlstream/`), managed with `uv`.
- `ruff` (lint + format), `mypy --strict` on `src/`, `pytest` (parametrized tests), `logging` with structured context.
- Don't write provider parsers: use kloppy, and fix kloppy upstream when needed.

## Commands
Setup: `uv sync`. Verifier (CI runs the same, plus Python 3.10/3.13 × kloppy minimum/latest):
```
uv run ruff check && uv run ruff format --check   # lint + format
uv run mypy                                       # strict, src/
uv run pytest                                     # unit + golden (golden skip offline)
```
