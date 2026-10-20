# 0002: NATS JetStream as the event backbone, embedded

- **Status:** accepted; amended by 0005 (Python client, NATS server runs as a separate process instead of embedded)
- **Date:** 2026-10-20

## Context
The pipeline needs durable, ordered, replayable streams with consumer offsets and deduplication. Options considered: building a custom log-structured broker, Kafka/Redpanda, NATS JetStream.

## Decision
Use **NATS JetStream**, with the NATS server **embedded** in the `spadlstream` binary.

## Rationale
- Written in Go and embeddable, so users run one binary with no separate services. This matters for the target users (analysts on laptops).
- Lightweight compared with JVM-based Kafka.
- Provides what we need: persistent streams, durable consumers with acks, message dedup (`Nats-Msg-Id`), a KV store.
- A custom broker would be a large effort duplicating mature software; effort goes into the domain instead (converters, corrections, processors).

## Consequences
- The pipeline depends on JetStream semantics (subjects, acks, redelivery).
- Event access sits behind a Go interface so another backend (e.g. Kafka) could be added later.
- `nats.go` has had JetStream API changes; code must target the current `jetstream` package API, verified against its docs.

## Amendment (ADR 0005)
The Go-specific points above no longer apply:
- The NATS server runs as a **separate process/container** (`docker compose up`), not embedded in a binary.
- The client is **`nats-py`**; code targets its current JetStream API, verified against its docs.
- Event access sits behind a Python `Protocol`, so another backend (e.g. Kafka) can still be added later.
