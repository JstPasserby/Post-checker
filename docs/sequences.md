## UML Sequence — Submit & Assess
```mermaid
sequenceDiagram
    autonumber
    actor U as Client
    participant API as FastAPI Router
    participant UC as SubmitPostHandler
    participant DOM as ModerationCase
    participant REPO as CaseRepository
    participant ACL as MLClient (ACL)
    participant ML as ML Service
    participant POL as Policy
    participant BUS as EventBus

    U->>API: POST /posts (image, caption)
    API->>UC: handle(SubmitPostCommand)
    UC->>DOM: ModerationCase.submit(post)
    DOM-->>UC: case (PENDING)
    UC->>REPO: save(case)

    UC->>ACL: assess(post)
    ACL->>ML: POST /v1/assess
    ML-->>ACL: {signals[], model_bundle_version}
    ACL->>ACL: translate → Assessment VO (validate categories, score ∈ [0,1])
    alt invalid payload
        ACL-->>UC: raise AssessmentContractError
        UC->>DOM: mark FAILED_ASSESSMENT
    else valid
        ACL-->>UC: Assessment
        UC->>DOM: attachAssessment(assessment)
        UC->>POL: evaluate(assessment)
        POL-->>UC: Decision
        UC->>DOM: decide(decision)
        UC->>REPO: save(case)
        UC->>BUS: publish(ModerationDecided)
    end
    UC-->>API: case view
    API-->>U: 201 {case_id, action}
```

## UML Sequence — Feedback → Retraining → Promotion
```mermaid
sequenceDiagram
    autonumber
    actor M as Moderator
    participant RV as Review Service
    participant MOD as Moderation Context
    participant OUT as Outbox Table
    participant EXP as Export Job
    participant ML as ML Lifecycle
    participant MON as Drift monitor
    participant TR as Stub trainer
    actor Admin
    participant REG as Model Registry

    M->>RV: correct decision
    RV->>MOD: POST /feedback
    MOD->>MOD: record FeedbackRecord
    MOD->>OUT: insert FeedbackRecorded\n(same transaction)

    opt Export job invoked with pending feedback
        EXP->>OUT: select unpublished FeedbackRecorded rows
        EXP->>EXP: serialize feedback_export.v1
        EXP->>ML: POST /v1/ingest/feedback (service bearer token)
        alt valid batch
            ML->>ML: persist new feedback IDs and skip duplicates
            ML-->>EXP: 202 {accepted, rejected, errors}
            EXP->>OUT: set published_at and commit
        else failed delivery
            EXP->>EXP: leave events unpublished for retry
        end
    end

    MON->>ML: Read the latest ingested feedback window
    MON->>MON: Compute disagreement and persist DriftReport
    alt disagreement exceeds threshold
        MON->>TR: Start training run
        TR->>TR: Derive metrics from run UUID and check bundle locally
        TR->>REG: Register CANDIDATE and complete training run
        Admin->>ML: POST /v1/models/{version}/promote with reason
        ML->>REG: Lock registry and check candidate
        alt valid candidate passes local smoke checks
            REG->>REG: Retire previous champion and promote candidate atomically
            ML-->>Admin: 200 with promoted version and previous champion
        else invalid stage or failed checks
            ML-->>Admin: 409 with registry unchanged
        end
    end

    MOD->>ML: POST /v1/assess
    ML->>REG: Read current champion
    REG-->>ML: Bundle version or none
    ML-->>MOD: Signals and champion version or fallback
    Note over MOD,ML: ML owns the champion. Moderation stores the returned version without a configuration update.
```
