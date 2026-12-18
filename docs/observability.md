# Observing the local services

## Rehearsal commands

From the repository root, start one demo with `make demo-stub` or `make demo-real`. Both bind only to loopback. The demo creates private credentials in `.env.demo.local`. Keep that file and the named volumes together. Avoid printing expanded Compose configuration, headers or the environment when sharing a terminal.

```sh
curl -fsS http://127.0.0.1:8000/v1/ready
curl -fsS http://127.0.0.1:8001/v1/ready
curl -fsS http://127.0.0.1:8501/_stcore/health
make demo-metrics
make demo-logs
```

Ctrl+C ends the log stream. The readiness routes are public. Moderation reports that the application has started. ML checks the configured registry and model when applicable. Readiness cannot guarantee the next assessment will meet its deadline.

Open [the dashboard](http://localhost:8501), select **Try sample** and **Analyze Post** for successful traffic. To produce an intentional 401 and inspect recent failures, run the following. The first command omits authorization by design.

```sh
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/v1/cases
docker compose -p post-checker-demo --env-file .env.demo.local -f docker-compose.demo.yml \
  logs --no-log-prefix --tail=100 moderation-api ml-service | grep -E '"severity":"(WARNING|ERROR)"'
make demo-metrics | grep -E 'errors_total|assessments_total|decisions_total'
```

For the standard development stack, use `docker compose logs --tail=100 moderation-api ml-service`. Supply a configured bearer key to read each service's metrics. The demo helper uses curl's header input on stdin to avoid putting key values in command arguments.

## Log interpretation

[Shared telemetry](../src/shared/observability.py) writes JSON application events to stdout. HTTP rows contain a UTC `timestamp`, `severity`, `service`, `event`, `request_id`, `method`, templated `path`, numeric `status` and `duration_ms`. Normal responses use INFO, 4xx use WARNING and 5xx use ERROR. A generated ID also travels in `X-Request-ID` on responses started inside the middleware. A separate ID is generated at each service. Background startup events may have a null request ID.

Look for `ModerationDecided`, `feedback_ingested`, `model_promoted`, `model_retired`, `model_ready`, `model_load_failed` and `registry_unavailable`. Failed assessments appear as HTTP errors on the corresponding routes. For instance, a moderation 503 with no matching ML traffic suggests a connectivity problem. Compare nearby ML readiness and model-load events. A 504 can precede a late ML completion.

The middleware records route templates such as `/v1/cases/{case_id}` and groups unrecognized routes as `unmatched`. It does not copy request bodies, images, captions, promotion reasons, authorization headers or query strings. Compose disables Uvicorn's separate access log. Server exception logging removes exception text that may contain request data. Startup and library messages can still have their own format. Treat operator logs as private.

## Metrics

Both APIs serve Prometheus text at `GET /metrics`, outside the versioned OpenAPI descriptions. Moderation accepts user or moderator credentials. ML accepts its recognized roles. Missing credentials yield 401. The same role checks as the corresponding API reads apply. The URLs are [moderation](http://127.0.0.1:8000/metrics) and [ML](http://127.0.0.1:8001/metrics).

| Counter | Labels in addition to service | Meaning |
|---|---|---|
| `post_checker_http_requests_total` | method, path, status | Completed requests, including probes and scrapes |
| `post_checker_http_request_duration_seconds_total` | method, path | Cumulative time in the ASGI application |
| `post_checker_http_errors_total` | method, path | Responses with status 400 or higher |
| `post_checker_decisions_total` | action | Locally dispatched decision events before transaction completion. Replaying a cached response emits no new decision |
| `post_checker_assessments_total` | none | POST attempts on the ML assessment endpoint, including invalid inputs |
| `post_checker_assessment_duration_seconds_total` | none | Total assessment endpoint time, including request handling and model work |
| `post_checker_assessment_errors_total` | none | Assessment responses with status 400 or higher |
| `post_checker_model_load_failures_total` | none | Failed bundle initialization or warm-up attempts. Cached unavailability does not repeat the load |

Each worker holds its own counters. Restarting resets them. Label combinations appear as observed. No caption, case, token, caller address or version appears in a metric label. The duration counters support means. The reported p95 comes from raw E2E timing samples.

## Optional Prometheus

Run `make monitor` after starting the demo. [The monitoring profile](../docker-compose.demo.yml) uses [this scrape configuration](../monitoring/prometheus.yml) and the demo user key mounted as a Compose secret. It scrapes both services every ten seconds. The local [targets page](http://localhost:9090/targets) should show both targets up within two intervals. The web UI on loopback port 9090 has no separate login. Keep it local. Storage is a bounded temporary filesystem with short retention. `make demo-down` removes the monitoring container while preserving the application volumes.

```sh
curl -fsS http://127.0.0.1:9090/-/ready
curl -fsSG http://127.0.0.1:9090/api/v1/query --data-urlencode 'query=up{job="post-checker"}'
```

In [Prometheus](http://localhost:9090), try these expressions after generating traffic. The mean is undefined when the denominator is zero.

```promql
sum by (service, status) (post_checker_http_requests_total)
sum by (action) (post_checker_decisions_total)
rate(post_checker_assessment_duration_seconds_total[5m]) / rate(post_checker_assessments_total[5m])
```
