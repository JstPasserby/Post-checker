## ER Diagram — Postgres

### Moderation

The `moderation` schema contains the six tables below. Columns are `NOT NULL` unless marked `NULL`.

```mermaid
erDiagram
    %% schema: moderation
    MODERATION_CASE {
        uuid id PK
        text image_key
        text image_sha256
        text caption
        text status
        text model_bundle_version "NULL"
        timestamptz assessment_produced_at "NULL — mirrors Assessment.produced_at; null until an assessment is attached"
        timestamptz created_at
        timestamptz decided_at "NULL"
    }
    SIGNAL {
        bigserial id PK
        uuid case_id FK "indexed"
        text category
        float score
        text model_version
    }
    DECISION {
        bigserial id PK
        uuid case_id FK, UK
        text action
        text primary_category "NULL"
        text severity "NULL"
        text reason
        text policy_version
        timestamptz created_at
    }
    FEEDBACK {
        bigserial id PK
        uuid public_id UK
        uuid case_id FK
        bool is_correct
        text corrected_label "NULL"
        text moderator_id "NULL"
        timestamptz created_at
    }
    OUTBOX {
        bigserial id PK
        text event_type
        jsonb payload
        timestamptz created_at
        timestamptz published_at "NULL"
    }
    IDEMPOTENCY_KEYS {
        text key PK
        text route
        text request_hash
        int response_status "NULL"
        jsonb response_body "NULL"
        uuid case_id FK "NULL"
        timestamptz created_at
    }

    MODERATION_CASE ||--o{ SIGNAL : has
    MODERATION_CASE ||--o| DECISION : has
    MODERATION_CASE ||--o{ FEEDBACK : receives

    MODERATION_CASE |o--o{ IDEMPOTENCY_KEYS : referenced_by
```

The feedback repository generates `feedback.public_id` (`UUID UNIQUE NOT NULL`) in Python with `uuid4()`. The API exposes it as `feedback_id`. The internal integer primary key remains `feedback.id`.

### Feedback outbox

Moderation saves feedback and its `FeedbackRecorded` outbox event in one transaction. The publisher scans unpublished events in ascending `id` order until it collects 100 complete records by default or reaches the end of the queue. It uses each event's `feedback_id` to resolve `feedback.public_id` and reads the case, decision and model bundle from this schema.

After a 2xx response from ML Lifecycle, the job sets `outbox.published_at` to the current UTC time for just the rows it sent and commits. A failed delivery leaves the timestamp null for retry. Incomplete records stay pending and can be exported once their data is complete. A duplicate acknowledgement also completes delivery.

### Idempotency keys

The primary key combines the route and client UUID as `<route>:<uuid>`. The request hash is the SHA-256 digest of the validated JSON body with sorted keys. A different hash for the same key returns HTTP 409.

| Committed state | Request handling |
| --- | --- |
| No row | Reserve the key and process a fresh request. |
| `response_status IS NULL` and `case_id IS NOT NULL` | Assessment returned a 5xx. The response body is SQL `NULL`. Retry assessment on the linked case. |
| `response_status IS NOT NULL` | Replay the terminal status and response body. |

The request transaction locks the key until it commits the case or feedback and the matching key state together. Post requests retain their case ID after success. Feedback requests leave `case_id` null. See [ADR-0010](adr/0010-sync-assessment-with-timeout.md).

### ML Lifecycle

The `ml_lifecycle` schema contains four tables. Columns are `NOT NULL` unless marked `NULL`.

```mermaid
erDiagram
    %% schema: ml_lifecycle
    FEEDBACK_INGEST {
        uuid id PK
        uuid feedback_id UK
        uuid case_id
        jsonb payload
        timestamptz received_at
    }
```

ML Lifecycle generates a UUIDv4 for `id`, stores the individual validated record in `payload` and records the UTC receipt time. The unique `feedback_id` prevents repeat imports across batches. Both `feedback_id` and `case_id` are external identifiers with no foreign keys to moderation. See [ADR-0005](adr/0005-feedback-export-published-language.md).

### Drift, training and model registry

Each drift check records a measurement. The domain derives `breached` from `value > threshold`. Both measurements use PostgreSQL double precision. The training dataset version is the SHA-256 digest of the feedback UUID bytes in window order. The run stores the window and threshold in `config`. Its metrics and finish time remain null while training runs.

The worker registers a candidate with a reference to its completed run. A manually registered bundle may have a null `training_run_id`. The only foreign key stays inside `ml_lifecycle`. The registry retains the original promotion timestamp after retirement.

```mermaid
erDiagram
    %% schema: ml_lifecycle
    TRAINING_RUN {
        uuid id PK
        text dataset_version
        jsonb config
        text status
        jsonb metrics "NULL"
        timestamptz started_at
        timestamptz finished_at "NULL"
    }
    MODEL_VERSION {
        text version PK
        uuid training_run_id FK "NULL"
        text artifact_path
        jsonb metrics
        text stage
        timestamptz registered_at
        timestamptz promoted_at "NULL"
    }
    DRIFT_REPORT {
        uuid id PK
        text metric_name
        float8 value
        float8 threshold
        timestamptz recorded_at
    }

    TRAINING_RUN |o--o{ MODEL_VERSION : produces
```
