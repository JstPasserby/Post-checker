# Architecture decision records

| # | Decision | Status | File |
| --- | --- | --- | --- |
| 0001 | Adopt domain-driven design | Accepted | [0001-adopt-ddd.md](0001-adopt-ddd.md) |
| 0002 | Separate moderation and model lifecycle data into two PostgreSQL schemas | Accepted | [0002-two-postgres-schemas.md](0002-two-postgres-schemas.md) |
| 0003 | Use an in-process event bus with a transactional outbox for feedback | Accepted | [0003-inprocess-bus-and-outbox.md](0003-inprocess-bus-and-outbox.md) |
| 0004 | Translate ML assessments through a moderation anti-corruption layer | Accepted | [0004-acl-moderation-ml.md](0004-acl-moderation-ml.md) |
| 0006 | Tag each assessment with the model bundle version | Accepted | [0006-model-bundle-version-tagging.md](0006-model-bundle-version-tagging.md) |
| 0007 | Model moderation policy as a versioned value object | Accepted | [0007-policy-as-value-object.md](0007-policy-as-value-object.md) |
| 0013 | Use UUIDv4 for case IDs and ISO 8601 UTC for API timestamps | Accepted | [0013-uuids-and-iso8601-utc.md](0013-uuids-and-iso8601-utc.md) |
| 0010 | Assess posts synchronously with a ten-second deadline | Accepted | [0010-sync-assessment-with-timeout.md](0010-sync-assessment-with-timeout.md) |
| 0011 | Authenticate moderation requests with environment-configured API keys | Accepted | [0011-api-keys-identity-out-of-scope.md](0011-api-keys-identity-out-of-scope.md) |
| 0014 | Return RFC 7807 Problem Details for moderation API errors | Accepted | [0014-rfc7807-errors.md](0014-rfc7807-errors.md) |
| 0005 | Use feedback_export.v1 as the published language for moderator feedback | Accepted | [0005-feedback-export-published-language.md](0005-feedback-export-published-language.md) |
| 0016 | Keep HTTPX below 0.28 for the FastAPI test client | Accepted | [0016-dependency-pin-fastapi-httpx.md](0016-dependency-pin-fastapi-httpx.md) |
| 0017 | Promote candidates atomically and protect the last champion | Accepted | [0017-model-promotion-rules.md](0017-model-promotion-rules.md) |
| 0008 | Keep late fusion behind the assessment contract | Accepted | [0008-late-fusion-for-mvp.md](0008-late-fusion-for-mvp.md) |
| 0009 | Fine-tune pretrained text models and use zero-shot CLIP | Accepted | [0009-finetune-pretrained-models.md](0009-finetune-pretrained-models.md) |
