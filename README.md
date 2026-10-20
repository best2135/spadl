# spadlstream

**Real-time football analytics pipeline in Go.** Converts match-event feeds from providers like StatsBomb and Opta into [SPADL](https://github.com/ML-KULeuven/socceraction), streams them through NATS JetStream, and computes live analytics such as expected threat (xT). Python tooling trains the models and lets analysts consume the stream from notebooks.

> **Status:** early development, nothing usable yet. See the [roadmap](docs/DESIGN.md#3-roadmap) and [current status](docs/STATUS.md).

## Planned features
- Go SPADL library with StatsBomb and Opta converters, validated against `socceraction`
- Single binary with embedded NATS JetStream; no other services needed
- Match replay at any speed using free StatsBomb open data
- Live xT and match state, with correct handling of provider corrections
- Browser dashboard and a Python client for analysts

## Documentation
- [Design](docs/DESIGN.md): requirements, architecture, roadmap
- [API](docs/API.md)
- [Architecture decision records](docs/adr/)
- [Contributing](CONTRIBUTING.md): workflow, git, bug process

## How this project is built
Developed with spec-anchored, AI-assisted development (Claude Code). Every spec is approved and every change reviewed by the maintainer, with CI-enforced tests. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License
[Apache-2.0](LICENSE). See [NOTICE](NOTICE) for third-party data attribution.
