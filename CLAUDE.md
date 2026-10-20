# CLAUDE.md

Rules for AI agents in this repo. Read this, then `docs/STATUS.md`, at the start of every session.

## Project
`spadlstream`: real-time football analytics. Provider feeds → SPADL → NATS JetStream → xT/match state → live dashboard. Go for the live path, Python for models and the analyst client.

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
- **Verify, don't recall.** Check real sources (`go doc`, upstream code, official docs) before using an API or format. Never invent names, IDs or signatures; list what you couldn't verify as an open question.
- **Done = the verifier passes** (`make lint test`, golden checks). Run it and show the output; never claim it.
- **Stuck rule:** same failure 3 times → stop and report the trace.
- **Protected tests:** don't weaken or change approved acceptance tests without approval.
- **Bugs:** failing test first, then root-cause fix.
- **Small PRs** (~400 lines). Keep spec, docs and `STATUS.md` true in the same change.
- **Git:** branch `feat/NNN-name` / `fix/name`, Conventional Commits. **Never push, merge or tag.**
- **Provider data:** never commit it or full-match outputs derived from it (`NOTICE`).
- **Docs:** don't add new doc files without need; extend existing ones.

## Conventions
- Go (latest stable): `gofumpt`, `golangci-lint`, table-driven tests, `go test -race ./...`, `log/slog`, errors wrapped with `%w`.
- Python: `uv`, `ruff`, `mypy`, `pytest`.
- Module: `github.com/best2135/spadlstream`.

## Commands
Not set up yet: will be `make lint`, `make test`, `make build` once v0.1 scaffolding lands.
