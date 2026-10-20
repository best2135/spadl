# 0003: SPADL as the canonical internal event format

- **Status:** accepted; amended by 0005 (providers are loaded with kloppy, then converted from kloppy's event model to SPADL)
- **Date:** 2026-10-20

## Context
Providers (StatsBomb, Opta, Wyscout) describe match events in incompatible formats. Processors and models should not care where an event came from.

## Decision
All provider data is converted to **SPADL** (Soccer Player Action Description Language, Decroos et al., KU Leuven) at ingest. Everything downstream consumes SPADL only. The Go `spadl` package follows `socceraction`'s definitions (action types, results, bodyparts, coordinate system) so outputs are directly comparable.

## Consequences
- Adding a provider means writing one converter; nothing downstream changes.
- Provider-specific detail not representable in SPADL is dropped (or kept as raw metadata if a need arises).
- Compatibility with `socceraction` is tested with golden files.
- Atomic-SPADL may be added later as a separate format.

## Amendment (ADR 0005)
- The SPADL definitions live in the Python module `spadlstream.spadl`, not a Go package, and match `socceraction`'s IDs and names.
- Providers are loaded with kloppy, so "adding a provider" means kloppy support plus, if needed, a fix upstream; we write one kloppy → SPADL converter, not one per provider.
