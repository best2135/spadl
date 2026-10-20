# 0004: No gRPC layer; NATS and HTTP/WebSocket are the interfaces

- **Status:** accepted
- **Date:** 2026-10-20

## Context
The original plan included gRPC for producer/consumer access to a custom broker. With NATS JetStream as the backbone (ADR 0002), clients can publish and subscribe through NATS directly, and browsers need HTTP/WebSocket anyway.

## Decision
No gRPC. Interfaces are the Python library, the CLI, NATS subjects (versioned JSON messages) and HTTP/WebSocket (`docs/API.md`).

## Consequences
- One fewer protocol, codegen toolchain and port to maintain.
- Python clients use `nats-py`; message schemas are documented in API.md.
- If typed cross-language contracts become necessary, add protobuf payloads over NATS first, not gRPC.
