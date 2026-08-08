# Reliable delivery with duplicate messages

Create `outputs/solution.als` and `outputs/report.md`. Do not use the network.

Model nodes, payloads, and messages in a retrying delivery protocol. Two distinct messages may have the same sender, receiver, and payload, and each message has its own pending, delivered, and acknowledged lifecycle. This identity requirement means messages must be atoms rather than only sender/receiver/payload tuples.

Define fully framed `send`, `deliver`, `ack`, `retry`, and `stutter` actions. Retrying a delivered but unacknowledged message returns that same message to pending; acknowledgement removes it from delivered and records it as acknowledged. Expose an event-kind view and a parameter-binding relation for every parameterized action. Exactly one concrete action occurs per transition.

Include:

1. A witness with two distinct messages having identical endpoints and payload.
2. A scenario that sends, delivers, retries, delivers again, acknowledges, then stutters forever.
3. Safety assertions forbidding simultaneous pending/acknowledged status and acknowledgement before delivery.
4. A liveness assertion that a continuously delivered message is eventually acknowledged, under a named weak-fairness premise local to that claim.

Give every command explicit exact scopes where identity matters, temporal horizons, and `expect` values. Execute every command using the bundled `alloy.jar`. The report must explain the message representation choice, observed outcomes, fairness boundary, scopes, horizons, and omitted implementation behavior.
