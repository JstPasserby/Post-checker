# ADR-0002: Separate moderation and model lifecycle data into two PostgreSQL schemas

Status: Accepted
Date: 2026-12-17
Related: [ADR-0001](0001-adopt-ddd.md), [ADR-0003](0003-inprocess-bus-and-outbox.md)

## Context

The [deployment diagram](../architecture.md) connects the moderation API and the model lifecycle worker to one PostgreSQL instance. The [ER diagram](../db.md) groups their records by the context that owns them.

## Options Considered

A shared schema would put all tables in one namespace and obscure ownership. Separate databases would provide stronger isolation at the cost of operating two databases. Two schemas keep ownership visible within a single database.

## Decision

Use two schemas in one PostgreSQL database. The `moderation` schema owns cases, signals, decisions, feedback and the outbox. The `ml_lifecycle` schema owns training runs, model versions and drift reports.

## Consequences

Positive: Each context has a distinct table namespace, and moderation can save feedback and its outbox entry in one transaction.
Negative: A shared database makes it easy for one context to depend on the other's table layout.
Mitigated by: The [feedback export sequence](../sequences.md) gives the training pipeline a `feedback_export.v1` file so it can consume corrections without querying moderation tables.
