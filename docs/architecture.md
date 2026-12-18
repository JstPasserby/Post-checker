## Context map
```mermaid
flowchart LR
    subgraph Core["Content Moderation — CORE"]
        CM[Moderation Context]
    end

    subgraph Supporting["Supporting"]
        ML[Model Lifecycle Context]
        RV[Review & Appeals Context]
    end

    subgraph Generic["Generic"]
        ID[Identity Context]
    end

    CM -->|"Customer–Supplier<br/>POST /v1/assess"| ML
    CM -->|"Published Language<br/>feedback_export.v1"| ML
    CM -->|"Events<br/>ModerationDecided"| RV
    RV -->|"Events<br/>FeedbackRecorded"| CM
    ID -.->|"OHS"| CM
    ID -.->|"OHS"| RV

    classDef core fill:#fde68a,stroke:#b45309,stroke-width:2px
    classDef sup fill:#bfdbfe,stroke:#1d4ed8
    classDef gen fill:#e5e7eb,stroke:#6b7280
    class CM core
    class ML,RV sup
    class ID gen
```
## UML Component Diagram

One PostgreSQL instance hosts two schemas. Moderation owns `moderation`, and the ML service and its worker own `ml_lifecycle`. Neither context queries the other schema. They exchange assessments and feedback over HTTP using [versioned contracts](../contracts/).

```mermaid
flowchart TB
    subgraph App["moderation-api · 8000"]
        API["FastAPI router"] --> APP["Moderation use cases"]
        APP --> DOM["ModerationCase and Policy"]
        APP --> ACL["Assessment client"]
        APP --> REPO["Case and feedback repositories"]
        EXP["Feedback export CLI"]
    end

    subgraph ML["ml-service · 8001"]
        ING["Feedback ingest"]
        MLS["Bundle inference or stub"]
        REG["Model registry"]
        MLS -->|champion| REG
    end

    subgraph Worker["ml-worker · one-shot CLI"]
        DRIFT["Drift monitor"] -->|threshold exceeded| TRAIN["Stub trainer"]
    end

    subgraph DB["PostgreSQL 16"]
        MODDB[("moderation")]
        MLDB[("ml_lifecycle")]
    end

    REPO --> MODDB
    EXP -->|outbox| MODDB
    EXP -->|POST /v1/ingest/feedback| ING
    ACL -->|POST /v1/assess| MLS
    ING --> MLDB
    REG --> MLDB
    DRIFT -->|read feedback| MLDB
    TRAIN -->|register candidate| MLDB

    classDef core fill:#fef3c7,stroke:#b45309,color:#451a03
    classDef ml fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef data fill:#d1fae5,stroke:#047857,color:#022c22
    class API,APP,DOM,ACL,REPO,EXP core
    class MLS,ING,REG,DRIFT,TRAIN ml
    class MODDB,MLDB data
```

## UML Deployment Diagram

```mermaid
flowchart LR
    subgraph Host["Local Docker Compose"]
        C1["moderation-api · 8000"]
        C2["ml-service · 8001"]
        C3["ml-worker · jobs profile"]
        C4[("postgres:16-alpine · 5432")]
        C1 -->|HTTP| C2
        C1 --> C4
        C2 --> C4
        C3 --> C4
        C4 --> V[("postgres-data volume")]
    end
```

Both APIs wait for PostgreSQL readiness. The optional worker runs one drift check and exits. The feedback publisher runs as a command in the moderation container. The moderation API writes uploaded images to a shared volume that ML mounts read-only. The ML service loads [local model bundles](models/README.md) for the active champion. With no champion or an explicit stub override it uses deterministic scores. By default a missing active bundle fails readiness with 503. The PostgreSQL volume persists across `docker compose down`.

GitHub Actions runs tests with a separate PostgreSQL service. Compose builds and startup checks run locally.
