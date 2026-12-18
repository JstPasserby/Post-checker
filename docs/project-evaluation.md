# Post Checker · project evaluation

**18 December 2026 · local university acceptance run**

The four requested deliverables were demonstrated locally. Docker Compose served the application, HTTP tests exercised its behavior, both APIs emitted logs and metrics, and the [requirements matrix](requirements-traceability.md) records the evidence and gaps. The original technical assignment was unavailable. The 24 entries below reflect a **reconstructed baseline**, including longer-term goals from the design documents.

## 1. Objectives

A reviewer should be able to submit an image and caption, understand the resulting moderation decision and record a correction. The system should preserve the model and policy versions used, deliver feedback across service boundaries, and expose failures for investigation.

## 2. Scope

The evaluation covers the local dashboard, two FastAPI services, PostgreSQL, file storage, CLI jobs, a deterministic assessment stub and one real CPU inference bundle. It distinguishes manual offline training from the simulated retraining worker. Public deployment, user identity management and autonomous enforcement remain outside the demonstrated scope.

## 3. Architecture

Moderation owns cases, policy decisions and feedback. ML Lifecycle owns assessment, feedback ingestion, drift reports, training runs and model versions. The development stack uses separate PostgreSQL schemas. Each side implements its own persistence ports. Versioned JSON contracts connect them through synchronous assessment and asynchronous feedback delivery. The Streamlit dashboard calls HTTP APIs. See [architecture](architecture.md), [persistence](db.md) and [design rationale](design-patterns.md).

## 4. Evaluation methodology

The [matrix](requirements-traceability.md) links each requirement to code, tests, observed behavior and limitations. Unit tests check state and policy rules. Integration tests exercise serialization, persistence, adapters and HTTP handlers. The [Compose harness](../tests/e2e/conftest.py) then starts real processes and [checks results](../tests/e2e/acceptance.py) through HTTP and job output.

Each E2E run gets independent keys, ephemeral loopback ports, temporary uploads and PostgreSQL data in memory. Stub acceptance uses writable PostgreSQL schemas for both contexts. Real acceptance seeds a private read-only SQLite registry with bundle B and uses PostgreSQL for moderation. Tests avoid inspecting database rows directly. The two modes answer different questions about the system.

## 5. Functional verification

| Requirement group | Observed evidence |
|---|---|
| F01–F05 · submit, score, decide and retrieve | A PNG upload returned the expected digest. A post returned 201 and a decided case. Retrieval preserved its UUID, decision and four scores within the contract range. The real run verified the fusion component tags. |
| F06–F08 · feedback and replay | User feedback was forbidden. A moderator obtained a stable receipt. Identical submissions replayed and changed input returned 409. Two publisher runs sent one record then zero. |
| F09–F12 · lifecycle | The worker observed one disagreement in one record and registered a candidate linked to the simulated run. Promotion required an admin. Subsequent assessment returned the promoted version. This checks orchestration only. |
| F13–F14 · reviewer experience | Both runs reached the frontend shell and health endpoint. Client tests cover retry behavior. Domain tests cover appeals and overrides, which lack public routes. |

## 6. Nonfunctional verification

N01–N07 cover local operation, acceptance testing, logs, metrics, recovery, contracts and roles. Compose configuration and health checks succeeded. The instrumentation uses route templates and bounded labels. On the live real demo, both Prometheus targets reported up. A deliberate unauthenticated request to the cases endpoint produced a 401 log entry and a matching error counter. Tests checked access control and excluded sample secrets and captions from logs. Generated contracts and OpenAPI descriptions stayed unchanged. N08–N10 identify gaps in delivery automation, identity and production evidence.

## 7. Automated test results

| Local check | Result |
|---|---|
| `pytest -q` with disposable PostgreSQL 16, offline CPU inference and local checkpoints | 225 passed, 0 failed, 0 skipped in 77.24 s |
| `ruff check src tests` and `ruff format --check src tests` | Passed, 126 files already formatted |
| `python scripts/export_schemas.py` and comparison with Git | No changes in published schemas |
| `python scripts/export_openapi.py` | Both generated files matched their pre-change SHA-256 checksums |
| Compose configuration, selected YAML and Flake8 hooks | Passed |

The regular suite emitted 62 third-party warnings from Starlette's multipart import and HTTPX's deprecated test client shortcut. The [CI workflow](../.github/workflows/ci.yml) uses Python 3.12, CPU PyTorch and PostgreSQL 16. It skips downloading CLIP, runs lint, tests and export checks. The local Python 3.10 run does not establish hosted workflow success.

## 8. End-to-end results

| Target | Passed | Failed | Skipped | End-to-end suite time |
|---|---:|---:|---:|---:|
| `make e2e` | 7 | 0 | 0 | 67.33 s |
| `make e2e-real` | 5 | 0 | 2 | 141.80 s |

The real run verified four signals from `fusion-bundle-2026-12-18-b`. It intentionally skips registry mutation and fault injection, both covered in stub mode. The first stub run exposed a harness issue when Docker reassigned the ML host port on restart. The harness now rediscovers ports after recovery. The table reports the complete rerun. The frontend check covers HTTP availability only. No assertion treats a specific prediction for the sample as ground truth.

## 9. Performance and latency

A CPU-only laptop ran each mode separately using Docker Compose v2.35.1. Startup measures fresh container creation through Compose health checks after image build. It excludes image downloads, builds and the separate real inference probe (4.37 s). Filesystem caches were uncontrolled. The client uploaded one image, warmed the application with a post and then made serial `POST /v1/posts` calls over a reused HTTP client. Every timed request used a new key. Timings include HTTP, persistence, assessment and policy, excluding upload, case retrieval and browser rendering.

| Mode | Startup | Timed requests | Median | Nearest-rank p95 | Errors |
|---|---:|---:|---:|---:|---:|
| Stub | 31.12 s | 10 | 52.52 ms | 98.91 ms | 0/10 (0%) |
| Real bundle B | 116.59 s | 5 | 215.98 ms | 504.34 ms | 0/5 (0%) |

Raw milliseconds in request order allow the calculations to be checked.

- Stub — 52.56, 54.99, 52.48, 50.34, 48.52, 52.32, 49.94, 70.41, 81.34, 98.91.
- Real — 504.34, 291.24, 215.26, 213.80, 215.98.

The sample size makes p95 the maximum in each run. The timed loop performs no retry. These measurements demonstrate feasibility for one warm client. They cannot establish a service-level objective, sustained throughput or tail behavior under load.

## 10. ML experiment results

The [existing text experiments](models/text-experiments.md) used a 50,000-row Civil Comments subset. The original split had 149 validation rows matching normalized training text. Grouping normalized comments kept matching strings together across the new 40,000/5,000/5,000 train, validation and test partitions. Cutoffs were selected on validation. The held-out test results below come from that earlier study.

| Classifier | Macro F1 | Micro F1 | Macro ROC AUC | Macro average precision |
|---|---:|---:|---:|---:|
| Standard TF-IDF logistic regression | 0.1984 | 0.4525 | 0.9044 | 0.2194 |
| Fresh two-layer BERT | 0.1872 | 0.4052 | 0.8478 | 0.1463 |

Only 20, 240, 11 and 13 test positives supported hate speech, harassment, NSFW and violence respectively. A model can rank positives relatively well while producing many false positives at a selected cutoff. One recovered threat changes recall by about 7.7 percentage points. The small F1 difference cannot establish a general winner. The T8 checkpoint used in the demo uses a different split. Neither result measures the demo's CLIP and weighted fusion accuracy.

## 11. Reliability and failure handling

Stopping the isolated ML container resulted in 503 and a retrievable failed case. Restarting ML and retrying with the same key completed that same case. A ten-second assessment deadline bounds synchronous waiting. Heavy CPU load can still cause 504 responses. Feedback and its outbox entry share a transaction. Publication can repeat after a lost acknowledgement. The receiving service deduplicates by feedback UUID. Pending incomplete records require later repair.

## 12. Maintainability and extensibility

Domain rules can run without a database or web framework. Repository and assessment adapters support isolated tests. A separate policy and versioned bundle allow independent changes. This separation also creates mapping code, two deployment units and a need for compatibility checks. Architecture tests and generated schema comparisons make some violations visible early.

## 13. Reproducibility

Follow [the setup and test commands](../README.md#university-acceptance). Run the two acceptance targets sequentially on a small machine. Each prints startup time, warm samples and a resource snapshot. The real run requires the original ignored weights. It checks the component tags so a stub fallback cannot count as real inference. Use [the monitoring guide](observability.md) to inspect traffic. The project ships aggregate experiment results separately from private inputs and checkpoints.

## 14. Resource requirements

The test machine used an Intel Core i5-1035G1 with 3.73 GiB available to Docker. One `docker stats --no-stream` snapshot per mode followed the timed requests. Each cell is memory in MiB followed by sampled CPU usage.

| Mode | Frontend | Moderation | ML | PostgreSQL | Sum of memory |
|---|---:|---:|---:|---:|---:|
| Stub | 40.02 / 0.00% | 79.89 / 0.19% | 73.64 / 0.17% | 86.86 / 0.08% | 280.41 MiB |
| Real | 38.68 / 0.00% | 96.40 / 1.66% | 769.20 / 44.42% | 73.41 / 0.08% | 977.69 MiB |

These snapshots exclude the browser, optional monitor and host overhead. Startup and build peaks can be higher. The [demo guide](../README.md#dashboard-demo) recommends 4 GB for Docker and at least 5 GB of free disk.

## 15. Fulfilled requirements

**19 of 24** reconstructed requirements were fulfilled within their stated scope. F01–F11 and F13 cover the working moderation and feedback path, registry operations, drift detection and dashboard. N01–N07 cover the demonstrated local operational properties.

## 16. Partially fulfilled requirements

**Three** requirements have working subsets. F12 simulates automated training and provides separate offline training scripts. F14 includes domain transitions and feedback without a complete public appeals workflow. N08 provides CI configuration but lacks automated delivery and hosted E2E evidence.

## 17. Unfulfilled requirements

**One** requirement is absent. N09, an external identity service, was explicitly deferred in [ADR-0011](adr/0011-api-keys-identity-out-of-scope.md). **One** remains unverified. N10 requires evidence for sustained production capacity and safe automatic moderation beyond the present measurements.

## 18. Known limitations

Feedback disagreement reflects the reviewers who submit corrections. A single disagreement can trigger the small demonstration window. Model scores lack multimodal calibration. The demo uses local shared credentials, ephemeral telemetry, a read-only registry and manually invoked jobs. Logs provide per-service correlation. The assessment budget, host CPU and filesystem storage limit concurrent use.

## 19. Future improvements

1. Collect an independently labeled multimodal evaluation set, measure rare-category errors and calibrate thresholds with human reviewers.
2. Require adequate feedback support before retraining. Evaluate real candidates on a held-out set before promotion.
3. Automate browser and Compose checks in CI, run concurrent load and recovery studies, and add durable monitoring and identity controls before wider deployment.

## 20. Conclusion

The local prototype supports a traceable moderation decision, a durable correction and a testable feedback loop. The most persuasive evidence is the observed recovery of the same failed case and the changed version returned after authorized promotion. Predictive safety and production capacity remain open questions. The [defense guide](defense.md) separates the live real-model demonstration from the isolated lifecycle tests.
