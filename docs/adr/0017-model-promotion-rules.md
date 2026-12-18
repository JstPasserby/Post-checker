# ADR-0017: Promote candidates atomically and protect the last champion

Status: Accepted
Date: 2026-12-18
Related: [ADR-0006](0006-model-bundle-version-tagging.md), [ADR-0011](0011-api-keys-identity-out-of-scope.md)

## Context

Assessments need a stable champion while admins review newly registered bundles.

## Options Considered

Separate promotion and retirement requests can leave a gap or multiple champions. A single transaction makes the switch visible to assessment readers at commit.

## Decision

An admin may promote only a candidate that passes local smoke checks. Serialize registry writes and retire existing champions in the same transaction as promotion. Direct retirement requires another champion to remain.

## Consequences

Positive: A failed promotion preserves the serving version.
Negative: A sole champion cannot be retired independently.
Mitigated by: Promote a replacement. If multiple champions already exist, reads select the latest promotion, breaking ties by descending version.
