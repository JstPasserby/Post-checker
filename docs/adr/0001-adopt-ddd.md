# ADR-0001: Adopt domain-driven design

Status: Accepted
Date: 2026-12-17
Related: [ADR-0002](0002-two-postgres-schemas.md), [ADR-0004](0004-acl-moderation-ml.md), [ADR-0007](0007-policy-as-value-object.md)

## Context

The [process diagrams](../processes.md) show two different lifecycles. A moderation case moves through assessment, decision and possible review. A training run produces a model candidate that may be promoted or rejected. Moderator feedback connects these workflows.

## Options Considered

A single application model would make feedback easy to share, but changes to training could affect case handling. Bounded contexts let each workflow define its own terms, rules and state transitions.

## Decision

Adopt domain-driven design with the bounded contexts in the [context map](../architecture.md). Content Moderation is the core domain, Model Lifecycle and Review & Appeals are supporting domains, and Identity is generic.

Use the [domain model](../domain.md) to assign responsibility for state changes. `ModerationCase` governs the lifecycle of a case. `TrainingRun` and `ModelVersion` govern training and model promotion respectively.

## Consequences

Positive: Moderation rules and model promotion criteria can evolve independently.
Negative: Each context needs a way to interpret data from the others.
Mitigated by: Use explicit interfaces such as `AssessmentProvider` and the versioned `feedback_export.v1` format at context boundaries.
