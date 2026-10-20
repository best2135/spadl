# 0002: NATS JetStream as the event backbone, embedded

- **Status:** accepted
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
