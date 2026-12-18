# Design patterns in Post Checker

The central design choice is to separate evidence from enforcement. ML Lifecycle scores the post. Moderation applies an independently versioned policy. A model change can therefore leave the policy, public response and audit fields intact. See [the architecture](architecture.md), [ADR-0001](adr/0001-adopt-ddd.md) and [ADR-0002](adr/0002-two-postgres-schemas.md).

All code paths below are relative to the repository root. The final column explains the cost of the choice, an alternative and what becomes harder without the pattern.

## Architecture and domain

```mermaid
flowchart LR
  HTTP[FastAPI create_post] --> UC[submit_post / assess_post / decide_case]
  UC --> Case[ModerationCase]
  Case --> Policy[Policy.evaluate]
  UC --> Repo[CaseRepository]
  UC --> Provider[AssessmentProvider]
  SQL[SqlCaseRepository] -. implements .-> Repo
  ACL[AssessmentACL] -. implements .-> Provider
  ACL -->|HTTP| ML[ML Lifecycle]
```

| Pattern and classification | Problem and implementation | Rationale, cost and alternative |
|---|---|---|
| Bounded contexts · DDD | A policy decision and a model score have different owners. `src/moderation/domain/model.py` defines `ModerationCase`. `src/ml_lifecycle/domain/model_version.py` defines `ModelVersion`. They have distinct schemas. | Each model evolves locally. HTTP introduces partial failures. A shared relational model would simplify joins but complicate independent changes. |
| Ports and adapters · architectural style | Use cases need storage and inference without framework coupling. `src/moderation/domain/ports.py` defines `CaseRepository`, `AssessmentProvider` and `EventPublisher`. `src/moderation/application/assess_post.py` consumes them. | The same use case accepts test doubles. Ports add wiring. Calling HTTPX and SQLAlchemy inline would make isolated transition tests harder. |
| Domain model · enterprise application pattern | Status alone cannot express valid behavior. `ModerationCase.decide` in `src/moderation/domain/model.py` and `Policy.evaluate` in `src/moderation/domain/policy.py` own the rules. | One implementation serves every caller. It requires mapping data back into objects. Transaction scripts would spread the rules across handlers. |
| Aggregate root · DDD | `ModerationCase.attach_assessment`, `retry`, `decide` and `close` in `src/moderation/domain/model.py` guard related state with `_require_status`. | The aggregate prevents deciding an unassessed case. Rehydration is more involved. Independent row updates make invalid combinations easier to persist. |
| Value object · DDD | `Signal` and `Assessment` in `src/moderation/domain/assessment.py` and `Rule` and `Policy` in `src/moderation/domain/policy.py` use immutable values with validation. | Value equality supports round-trip tests. Changes require new values. Plain dictionaries would require repeated validation. See [ADR-0007](adr/0007-policy-as-value-object.md). |
| Application service · enterprise application pattern | `record_feedback` in `src/moderation/application/record_feedback.py` checks the case, calls its writer, enqueues an event and publishes locally. | Central orchestration keeps I/O outside domain objects. More collaborators must be supplied. A controller-only implementation would be harder to use outside HTTP. |

**Dependency inversion** is a principle. The caller depends on a role such as `AssessmentProvider`. **Dependency injection** is the wiring technique. In `src/moderation/infrastructure/api/deps.py`, `get_case_repo` and `get_assessment_provider` supply implementations through FastAPI `Depends`. This separates construction from use and lets tests override providers. It costs an extra layer of indirection. Hard-coded construction would couple tests to live services. Neither principle requires a GoF container pattern.

## Storage and integration

```mermaid
sequenceDiagram
  participant F as record_feedback
  participant DB as Moderation transaction
  participant B as InProcessEventBus
  participant J as Export job
  participant M as ML ingest
  F->>DB: Insert feedback and outbox
  F->>B: Publish local FeedbackRecorded
  DB->>DB: Commit on successful scope exit
  J->>DB: Read complete pending records
  J->>M: POST feedback_export.v1
  M->>M: Deduplicate feedback_id and commit
  M-->>J: 202 with counts
  J->>DB: Mark sent rows published and commit
```

| Pattern and classification | Problem and implementation | Rationale, cost and alternative |
|---|---|---|
| Repository · enterprise application / DDD | `SqlCaseRepository.get` and `save` in `src/moderation/infrastructure/persistence/repositories.py` provide an aggregate-oriented API. | Storage queries stay local. Custom queries need additional methods. Calling the session from each use case would make alternate storage harder. |
| Data Mapper · enterprise application | `case_to_row` and `case_from_row` in `src/moderation/infrastructure/persistence/repositories.py` translate a case, ordered signals and decision. | Domain objects stay independent of ORM instrumentation. Mapping code must track schema changes. Active Record would make framework-free domain testing harder. |
| Unit of Work · enterprise application | `get_session` in `src/moderation/infrastructure/persistence/db.py` uses SQLAlchemy's session and transaction context. Dependencies reuse the same session for the write and its outbox entry. | One commit or rollback covers the group. The synchronous ML call can prolong a transaction. Independent repository commits could leave feedback without an event. There is no custom UnitOfWork class. |
| Adapter · GoF structural | `AssessmentACL.assess` in `src/moderation/infrastructure/ml_client/acl.py` implements the domain port with an HTTP POST and typed error translation. | Provider details stay behind one interface. It adds conversion code. Inline HTTP calls make provider substitution harder. |
| Anti-corruption layer · DDD integration | In the same file, `_translate` validates the external schema, converts category and score values and requires offset-aware time before constructing `Assessment`. | Prevents malformed evidence entering policy. Contract changes require coordination. Sharing ML DTOs directly would make semantic independence harder. See [ADR-0004](adr/0004-acl-moderation-ml.md). |
| Domain events · DDD | `PostSubmitted`, `AssessmentCompleted`, `ModerationDecided` and `FeedbackRecorded` live in `src/moderation/domain/events.py`. The application publishes completed steps. | Consumers can react to facts. Event definitions need maintenance. Direct callbacks would tie use cases to each new reaction. These events do not reconstruct state. |
| Observer / local publish-subscribe · GoF behavioral | `InProcessEventBus.subscribe` and `publish` in `src/moderation/infrastructure/bus/inprocess.py` dispatch by event type. `get_event_bus` in `src/moderation/infrastructure/api/deps.py` subscribes `log_decision`. | Synchronous local dispatch avoids a broker. Handlers execute before commit and can fail the request. Direct log calls would make adding subscribers harder. |
| Transactional outbox · integration | `SqlOutbox.enqueue` in `src/moderation/infrastructure/persistence/outbox.py` and `run_once` in `src/moderation/infrastructure/export/job.py` separate the transaction from delivery. | Survives a publisher restart. Polling adds lag and a lost acknowledgment can cause replay. A direct HTTP call during feedback creation makes atomic recovery harder. See [ADR-0003](adr/0003-inprocess-bus-and-outbox.md). |
| Published language · DDD integration | `FeedbackExportBatch` in `src/moderation/infrastructure/export/schemas.py` defines the wire format in `contracts/feedback_export.v1.schema.json`. | Both contexts can validate independently. Schema evolution costs coordination. Reading private tables would make ownership harder to enforce. See [ADR-0005](adr/0005-feedback-export-published-language.md). |
| Idempotent consumer · integration | `ingest_feedback` in `src/ml_lifecycle/infrastructure/api/routers/ingest.py` uses a unique feedback ID, conflict-ignore insert and a commit before acknowledgment. | A repeated delivery cannot inflate the sample. The first record wins even if a replay differs. Batch-only deduplication would miss rebatched records. |
| Idempotent receiver · integration | `create_once` in `src/moderation/infrastructure/api/idempotency.py` uses `claim_idempotency_key` in `src/moderation/infrastructure/persistence/repositories.py`. It locks a route/key pair and compares a validated body hash. | A retry can reuse a result or resume a failed case. Keys consume space and are shared across callers on that route. Disabling the UI button alone cannot protect network retries. See [ADR-0010](adr/0010-sync-assessment-with-timeout.md). |

The key distinction appears in `src/moderation/application/record_feedback.py`. Both writes use the same session supplied by the request. The local subscriber runs immediately, before the session commits.

```python
record = feedback.record(command)
outbox.enqueue(record)
bus.publish(
    FeedbackRecorded(case.id, command.is_correct, command.corrected_category)
)
```

If the process stops after commit, the pending row allows a later CLI invocation to deliver the event. If the receiver commits but the acknowledgment is lost, the unique feedback ID protects the ingest count on retry.

## Serving and lifecycle

```mermaid
flowchart LR
  D[Feedback disagreement] -->|Above threshold| R[Stub training run]
  R --> C[Candidate]
  C -->|Admin and smoke checks| H[Champion]
  H -->|Replaced| T[Retired]
  H --> V[Version lookup]
  V --> B[Bundle cache]
  B --> A[Assessment signals]
```

| Pattern and classification | Problem and implementation | Rationale, cost and alternative |
|---|---|---|
| Model registry · ML lifecycle | `SqlModelVersionRepository` in `src/ml_lifecycle/infrastructure/persistence/repositories.py` stores stage, metrics, artifact path and run ID. `champion` selects the active version. | Central metadata makes decisions traceable. Runtime still needs matching files in the models directory. A hard-coded path complicates auditing and rollout. See [ADR-0006](adr/0006-model-bundle-version-tagging.md). |
| Champion–challenger lifecycle · ML lifecycle | `promote` in `src/ml_lifecycle/application/registry.py` smoke-checks a candidate and retires previous champions. `lock_registry` in `src/ml_lifecycle/infrastructure/persistence/repositories.py` serializes writers. | A reviewer controls replacement. This is stage management only, with no parallel traffic or automatic quality comparison. Replacing a file in place would obscure which version served a case. See [ADR-0017](adr/0017-model-promotion-rules.md). |
| Facade · GoF structural | `Bundle.assess` in `src/ml_lifecycle/infrastructure/inference/bundle.py` coordinates text, image and fusion behind one method. | The router needs one operation. The facade must evolve with components. Direct orchestration in the route would complicate reuse for warm-up. |
| Lazy initialization and cache · enterprise implementation techniques | `Inference.load` in `src/ml_lifecycle/infrastructure/api/inference.py` coordinates startup and first use. `Bundle.load` in `src/ml_lifecycle/infrastructure/inference/bundle.py` caches by resolved directory and version under a lock. | Avoids repeated checkpoint reads. Warm-up eagerly exercises the same path. Per-process caches retain memory across versions. Loading on every call would threaten the deadline. |

**Factory and strategy qualifications.** `get_session_factory` in `src/moderation/infrastructure/persistence/db.py` returns SQLAlchemy's configured `sessionmaker`. This is a factory idiom that centralizes session construction. Inline construction risks inconsistent settings. `Fusion.fuse` in `src/ml_lifecycle/infrastructure/inference/fusion.py` switches between weighted arithmetic and an MLP in one class. A GoF Strategy would extract interchangeable algorithm objects, adding interfaces that would help if more algorithms arrive. The current branch alone does not establish that pattern. The registry's injected `smoke_test` callable is an example of a replaceable validation policy.
