# ADR-0004: Translate ML assessments through a moderation anti-corruption layer

Status: Accepted
Date: 2026-12-17
Related: [ADR-0001](0001-adopt-ddd.md), [ADR-0006](0006-model-bundle-version-tagging.md), [ADR-0007](0007-policy-as-value-object.md)

## Context

In the [submission sequence](../sequences.md), the ML service returns signals and a model bundle version from `/assess`. Moderation needs a valid `Assessment` before it can apply policy. An unknown category or an out-of-range score could otherwise affect a decision.

## Options Considered

Passing the response directly to policy would couple business rules to the ML response format. Validating it in each application handler would duplicate the checks. A single adapter can handle both validation and translation.

## Decision

Use `MLClient` as the anti-corruption layer behind the [`AssessmentProvider` port](../domain.md). Check that each category is recognized and each score falls in the inclusive range from 0 to 1. Translate valid signals and the bundle version into a moderation `Assessment`.

If the response violates the contract, `MLClient` raises `AssessmentContractError`. The submission handler marks the case `FAILED_ASSESSMENT` and skips policy evaluation.

## Consequences

Positive: Policy receives validated domain values, and changes to the response format stay in the adapter.
Negative: A contract mismatch can leave a case awaiting assessment.
Mitigated by: The [case state machine](../domain.md) allows a failed case to return to `PENDING` for retry once the mismatch is resolved.
