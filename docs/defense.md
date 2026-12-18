# University defense guide

## Opening statement · 60 seconds

Post Checker evaluates a post containing a picture and a caption. The ML service produces four scores. A separate moderation policy turns them into allow, review or block. Each case records the policy and model bundle versions so a reviewer can investigate a decision later.

A moderator can record a correction. The application saves that feedback and a delivery event together. A publisher sends the corrections to ML Lifecycle, where stable feedback IDs prevent double counting. A worker measures disagreement and can register a simulated training candidate. An administrator controls promotion.

The demonstration uses a fine-tuned two-layer BERT model, zero-shot CLIP and weighted fusion. The models make mistakes, particularly on rare categories. I will show a real assessment, the evidence behind it, how a human can disagree and how the system recovers from service failure. The objective is a reproducible engineering prototype with measurable limitations.

## Presentation plan · five minutes

| Time | Slide and claim | Evidence |
|---|---|---|
| 0:00–0:50 | Explain the moderation problem and why a score alone is insufficient. | Opening statement and [scope](requirements-traceability.md) |
| 0:50–1:45 | Show two bounded contexts and the direction of dependencies. | [Component diagram](architecture.md) and [pattern rationale](design-patterns.md) |
| 1:45–2:35 | Follow a request through upload, assessment, policy and persistence. | [Sequences](sequences.md) and [tables](db.md) |
| 2:35–3:35 | Explain late fusion, class imbalance, duplicate grouping and validation-only threshold selection. | [Experiments](models/text-experiments.md) |
| 3:35–4:30 | Explain replay, failure recovery, outbox delivery, drift and controlled promotion. | [Acceptance evidence](project-evaluation.md) |
| 4:30–5:00 | State the operational and model limits. Propose a labeled multimodal evaluation before real enforcement. | [Evaluation conclusion](project-evaluation.md) |

## Live demonstration · five minutes

Before class, run the opt-in acceptance tests from the repository root on a machine with Docker Compose v2.24.4+, Make and the project virtual environment. Budget several minutes. These commands use separate temporary projects. Avoid a second copy of CLIP on a small laptop.

```sh
make e2e
make e2e-real
make demo-real
make monitor
```

The real targets require [local T8 artifacts](../README.md#dashboard-demo). Leave the demo running once ready. Keep the final test output, [demo walkthrough](demo.md) and the [evaluation](project-evaluation.md) available offline. The optional monitor needs the Prometheus image.

1. **0:00–0:45** Open [Post Checker](http://localhost:8501). Check the mode, both readiness indicators and the experimental-model warning. Select **Try sample**, then **Analyze Post**.
2. **0:45–1:40** Compare the strongest score and its policy threshold. Expand **Technical details** to show the case UUID and fusion version. Explain that a high score can be a false positive.
3. **1:40–2:30** Mark a mistaken decision incorrect and suggest **Allow** for the benign lake. Submit once. Find the same ID in **Moderation History**. The original decision remains available.
4. **2:30–3:30** Open **ML Experiments**. Switch from validation to held-out test. Compare the 0.1984 and 0.1872 macro F1 results. Show rare-class support and distinguish the original T8 split. Open **Model Lifecycle** to show the isolated champion.
5. **3:30–5:00** Show the log and counter commands below. Open [Prometheus](http://localhost:9090/targets) if running. Use the recorded stub test output to explain recovery and promotion. The real demo has no writable ML registry or running publisher.

```sh
curl -fsS http://127.0.0.1:8000/v1/ready
curl -fsS http://127.0.0.1:8001/v1/ready
make demo-metrics
make demo-logs
```

Stop following logs with Ctrl+C. After class use `make demo-down`. This preserves demo volumes. See [observability](observability.md) for traffic and queries.

## Architecture notes

- **Services and database.** Streamlit calls FastAPI over HTTP. Moderation owns cases, signals, decisions, feedback, idempotency and the outbox. In the normal stack ML owns ingest, drift reports, training runs and bundle metadata. Both use PostgreSQL 16 with schema-local tables. The demo replaces the ML database with a temporary read-only SQLite registry. A shared directory holds uploads.
- **ML path.** BERT transforms caption tokens into independent scores. CLIP compares an image against each label prompt and a neutral prompt. Bundle B combines the two sets using weighted averaging. The ACL validates and converts the response. Moderation chooses the highest score, breaks ties by input order and applies that category's block and review thresholds.
- **Assurance.** Domain tests isolate behavior. Integration tests exercise SQLAlchemy, ASGI and schemas. Compose acceptance tests cross process boundaries over HTTP and invoke the actual CLI jobs. CI checks Python code, PostgreSQL-backed tests and generated interfaces. Deployment remains manual.
- **Operations.** Request logs record templated paths, status and duration. Prometheus counters measure activity and errors per process. Dashboard benchmark numbers come from saved offline aggregates. The drift measure is a third, distinct signal derived from moderator feedback.

## Recovery

If real inference times out, wait for readiness, close memory-heavy tasks and retry the same inputs without clearing the form. Inspect `make demo-logs`. For unavailable weights, use `make demo-stub` and refresh the page. Explicitly describe the changed mode. Stop a competing local stack only if you own it. For an occupied frontend port use `make demo-real FRONTEND_PORT=8502` and open port 8502.

If Docker is unavailable, run `make frontend` locally with its dependencies already installed and use **ML Experiments**. The live pages require reachable APIs. Present earlier acceptance output and the [architecture](architecture.md) as recorded evidence. Do not describe this fallback as live inference.

## Likely questions

1. **Why DDD?** A moderation case has legal transitions and policy invariants. Keeping them with the aggregate makes them testable independently of FastAPI.
2. **Why two bounded contexts?** Moderation owns enforcement and feedback. ML Lifecycle owns prediction and model changes. Their release cycles and vocabulary differ.
3. **Why PostgreSQL?** Transactions, row locks and unique constraints support atomic feedback, replay control and concurrent registry updates. JSONB accommodates versioned event payloads.
4. **Why SQLAlchemy?** Its typed mappings and session coordinate changes across tables. Explicit mappers preserve a framework-free domain.
5. **Why Docker Compose?** It supplies service DNS, volumes, reproducible startup order and health checks on one laptop. It offers no multi-host failover.
6. **Why FastAPI?** Typed validation, dependency injection and OpenAPI generation reduce HTTP glue and support contract checks.
7. **Where is dependency inversion?** `assess_post` requests an `AssessmentProvider`. Infrastructure supplies `AssessmentACL`. Tests supply a fake.
8. **Why Repository?** `SqlCaseRepository` reconstructs one aggregate from case, signal and decision rows. The application can work with a case without SQL.
9. **What is the Unit of Work?** The request-scoped SQLAlchemy session commits on successful context exit and rolls back on exceptions. Repositories share that session.
10. **Why Transactional Outbox?** A committed correction must survive a publisher outage. One transaction writes the feedback and pending event.
11. **What if delivery succeeds and acknowledgment is lost?** The next job can resend. ML has a unique feedback ID and ignores duplicate inserts.
12. **Is processing exactly once?** No. Delivery can repeat. Uniqueness protects the ingest effect while the stored ID exists.
13. **What if ML fails?** A bad response, unavailability or timeout gives 502, 503 or 504. The case persists as FAILED_ASSESSMENT. An identical retry resumes it.
14. **What does idempotency guarantee?** The route and key bind a validated body hash. Success replays the original response. Changed input returns 409. Failed assessment keeps the case reference. Uploads are separate.
15. **Can users see each other's cases?** The prototype authorizes by role with no ownership model. Keep the dashboard local.
16. **What is the ACL?** An anti-corruption layer validates JSON Schema and translates wire strings and offset-aware times into moderation values and errors.
17. **What distinguishes unit, integration and E2E tests?** A pure policy test checks thresholds. A SQL round trip checks mapping. Compose tests drive real processes through HTTP and CLI jobs.
18. **What proves persistence?** A fresh HTTP lookup returns the same case, decision and feedback IDs. Repository tests also round-trip the value objects. This is separate from disaster recovery testing.
19. **What does the registry store?** A version, stage, artifact reference, metrics, timestamps and optional training-run ID. Weight files live separately.
20. **How does promotion work?** An admin requests a candidate. A registry write lock, smoke checks and a transaction protect retirement and replacement. A sole champion cannot be retired directly.
21. **Does the worker really retrain?** The worker simulates a run with deterministic metrics. Local text training is real. Connecting corrected data to evaluated training is future work.
22. **What is data drift?** A change in input distribution, for example more short captions. Detecting it needs comparable input statistics over time.
23. **What is concept drift?** The relationship between input and expected label changes, for example a formerly harmless phrase becomes abusive in context.
24. **What does this monitor detect?** It measures the fraction of recent reviewed decisions marked incorrect. Defaults are 200 records and a strict threshold above 0.15. Review selection can bias the result.
25. **Why is F1 low?** There are only 11–20 held-out positives for each rare proxy. Poor separation causes many false positives or missed examples, depressing precision or recall.
26. **Why can ROC AUC look stronger?** It measures ranking across thresholds. With many negatives, a low false-positive rate can still produce more false positives than true positives. Average precision helps show this.
27. **Why did logistic regression beat BERT?** TF-IDF may capture explicit lexical cues effectively. The small transformer had limited training. The observed 0.0112 macro F1 difference does not establish a cause or a reliable winner.
28. **How was leakage reduced?** T8.1 grouped normalized duplicates, fitted features on training rows and chose thresholds on validation. The original T8 model has overlapping data and is reported separately.
29. **Why late fusion?** It supports independent text and image components with transparent arithmetic. Weighted averaging misses interactions such as sarcasm dependent on the picture.
30. **Why not show a confidence percentage?** The API supplies uncalibrated per-category scores. No calibration evidence supports a probability claim.
31. **How do you correlate failures?** Match the response's X-Request-ID to that service's JSON record, then inspect time, route and status. Cross-service tracing remains future work.
32. **Why are metric labels bounded?** Case IDs and free text would create unbounded series and could expose private inputs. Route templates aggregate equivalent requests.
33. **What limits scalability?** CPU inference, per-process checkpoint memory, synchronous database transactions, local uploads and manual jobs. Sequential timing cannot establish concurrent throughput.
34. **What is missing from CI/CD?** No automatic deployment or real-model gate. GitHub Actions skips pretrained CLIP and leaves Compose acceptance to local runs.
35. **Which requirements are incomplete?** Automated real retraining, public appeals, full identity and deployment automation. Production safety and capacity remain unverified.
