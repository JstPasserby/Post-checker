# ADR-0007: Model moderation policy as a versioned value object

Status: Accepted
Date: 2026-12-17
Related: [ADR-0001](0001-adopt-ddd.md), [ADR-0004](0004-acl-moderation-ml.md), [ADR-0006](0006-model-bundle-version-tagging.md)

## Context

In the [moderation process](../processes.md), the same assessment can lead to different actions as thresholds change. A reviewer needs to know which rules produced the original decision, independently of the model bundle that produced the signals.

## Options Considered

Embedding thresholds in the submission handler would tie rule changes to request handling. A mutable policy entity would require tracking changes over its lifetime. A versioned value object captures the rules used for a particular evaluation.

## Decision

Represent [`Policy`](../domain.md) as an immutable value object defined by its version and collection of rules. Each rule specifies a category, threshold and severity. `Policy.evaluate(assessment)` returns a `Decision` that carries the policy version alongside the action, primary category, severity and reason.

## Consequences

Positive: Tests can evaluate a fixed assessment against different rule sets without calling the ML service.
Negative: Changing a threshold requires a new policy version, and a decision alone cannot reconstruct the full rule set.
Mitigated by: Record the applied version in [`DECISION.policy_version`](../db.md) so reviewers can identify the rule set needed to reproduce the decision.
