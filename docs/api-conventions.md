# Moderation API conventions

## Routes and access

The public moderation API uses the `/v1/` URL prefix. Send `Authorization: Bearer <token>` on every route except `GET /v1/health` and `GET /v1/ready`. Configure the stub with comma-separated `token:role` pairs in `API_KEYS`. An empty configuration grants no access. See [ADR-0011](adr/0011-api-keys-identity-out-of-scope.md).

| Method and path | Role | Success |
| --- | --- | --- |
| `POST /v1/uploads` | user | 201 with storage key, SHA-256 digest and expiration |
| `POST /v1/posts` | user | 201 with case ID, status, decision and creation time |
| `GET /v1/cases` | user or moderator | 200 with a page of cases |
| `GET /v1/cases/{case_id}` | user or moderator | 200 with assessment, decision and feedback summaries |
| `POST /v1/feedback` | moderator | 201 with feedback ID and creation time |

## ML feedback ingest

The ML service accepts `POST /v1/ingest/feedback` with `Content-Type: application/json` and `Authorization: Bearer <token>`. Configure `<token>:service` in the ML service's `API_KEYS`. Missing or unknown tokens return 401. A valid key with a different role returns 403.

Send a [feedback_export.v1 batch](../contracts/feedback_export.v1.schema.json). A schema violation, including an unknown version, returns 422 before any records are written. A valid batch returns 202 with `accepted`, `rejected` and `errors`. For example, when the second record is a duplicate, the response is

```json
{"accepted": 1, "rejected": 1, "errors": [{"record_index": 1, "reason": "duplicate"}]}
```

Run `make export-feedback` once per batch with the moderation `DATABASE_URL` and the bare token in `SERVICE_API_KEY`. The publisher defaults to `http://ml-service:8001/v1/ingest/feedback`. When running on the host against Compose, set `MODERATION_INGEST_URL=http://127.0.0.1:8001/v1/ingest/feedback`.

## ML model registry

Configure bearer keys in the ML service's `API_KEYS`. The registry accepts `user`, `moderator`, `service` and `admin` for reads. Only an `admin` may change the registry. Missing or unknown credentials return 401 and insufficient permissions return 403.

| Method and path | Role | Success |
| --- | --- | --- |
| `GET /v1/models` | Any authenticated role | 200 with `items` and `next_cursor` |
| `GET /v1/model-info` | Any authenticated role | 200 with `champion`, `categories` and `degraded` |
| `POST /v1/models/{version}/promote` | admin | 200 with `version`, `stage`, `promoted_at` and `previous_champion` |
| `POST /v1/models/{version}/retire` | admin | 200 with the retired model |

List versions in ascending order. Use `stage=CANDIDATE`, `CHAMPION`, `REJECTED` or `RETIRED` to filter. The default page size is 50, with `limit` from 1 to 200. Pass the last page's non-null `next_cursor` as the exclusive `cursor` and keep the same filter.

Send a nonblank reason such as `{"reason":"Reviewed validation metrics"}` when promoting. Retirement takes no body. Unknown versions return 404. Invalid transitions and failed promotion checks return 409. Registry errors use RFC 7807 Problem Details. See [ADR-0017](adr/0017-model-promotion-rules.md).

The existing internal `POST /v1/assess` uses the ML registry's champion on every request. With no champion, model info reports `champion: null` and `degraded: true`. Assessment logs a warning and uses `bundle-2025-01-01-a`. A promotion changes the bundle tag while stub scores remain deterministic.

### Running a drift check

Set `DATABASE_URL` for the ML database and run `make drift-check`. Each invocation examines the newest `DRIFT_WINDOW` feedback records (default 200), ordered by receipt time and then UUID descending. Disagreement is the fraction marked incorrect, or zero for an empty window. The command prints a JSON summary.

A value strictly above `DRIFT_THRESHOLD` (default 0.15) starts one stub run per invocation, even for an unchanged window. The worker generates metrics from the run UUID and registers the first free suffix from `a` through `z` for the UTC date. A full day of 26 versions causes a failed run and a nonzero exit. The stub writes no model artifacts. An admin must promote the candidate separately.

## Bodies and identifiers

Use `Content-Type: application/json` for posts and feedback. Successful responses use JSON. For uploads, send one file as `multipart/form-data` with a boundary. The service writes the bytes under a generated name in `UPLOADS_DIR` (default `uploads/`). The returned expiration is one hour after upload. This stub does not automatically remove expired files.

Submit the returned `storage_key` and 64-character hexadecimal `sha256` in `image_ref` alongside a nonblank `caption`. Feedback requires `case_id` and `is_correct`. Optional fields are `corrected_action`, `corrected_category` and `comment`. The internal outbox event includes all three. The published record excludes the comment. Case summaries include the correction category, correctness, feedback ID and creation time.

Use UUID strings for public identifiers. Cases use UUIDv4. The API returns the UUIDv4 stored in `feedback.public_id` as `feedback_id`. Serialize times as ISO 8601 UTC with a trailing `Z`, for example `2026-12-17T10:15:00Z`. See [ADR-0013](adr/0013-uuids-and-iso8601-utc.md).

## Idempotent creates

Send `Idempotency-Key: <uuid>` on `POST /v1/posts` and `POST /v1/feedback`. Keys are scoped to the route. Reusing a key with the same validated JSON body replays the stored status and body. Object key order does not matter. Changing the body returns HTTP 409. A request rejected before a write does not consume the key.

The post request waits up to ten seconds for assessment. A contract error, unavailable service or timeout leaves the case in `FAILED_ASSESSMENT`. The API never caches 5xx responses. Retry with the same key and body to reassess the original case. After success, identical retries replay the stored HTTP 201 response. See [ADR-0010](adr/0010-sync-assessment-with-timeout.md).

## Pagination

`GET /v1/cases?status=DECIDED&limit=50` returns cases in ascending UUID order. The optional `status` filter accepts a [case status](domain.md). The default limit is 50 and the allowed range is 1–200.

```json
{
  "items": [
    {
      "case_id": "be877673-afa9-4618-94cb-a32a80e2022a",
      "status": "DECIDED",
      "created_at": "2026-12-17T10:15:00Z"
    }
  ],
  "next_cursor": null
}
```

Pass a non-null `next_cursor` as the next request's `cursor` with the same filter. The cursor is exclusive. A null value means there are no more cases.

## RFC 7807 errors

Errors use `application/problem+json` and the five fields defined in [ADR-0014](adr/0014-rfc7807-errors.md). Clients should branch on `type` and `status`. The `instance` identifies the request path.

```json
{
  "type": "idempotency-key-conflict",
  "title": "Conflict",
  "status": 409,
  "detail": "This key was used with a different body.",
  "instance": "/v1/posts"
}
```

| HTTP status | Problem type | Cause |
| --- | --- | --- |
| 400 | `invalid-idempotency-key`, `domain-error`, `bad-request` | Missing or invalid key, invalid domain input or malformed upload |
| 401 | `not-authenticated` | Missing or unknown bearer token |
| 403 | `forbidden` | Wrong role |
| 404 | `not-found` | Unknown case or path |
| 405 | `method-not-allowed` | Unsupported method |
| 409 | `invalid-transition`, `idempotency-key-conflict` | Operation conflicts with case state or an earlier request |
| 415 | `unsupported-media-type` | Wrong content type |
| 422 | `schema-violation` | Invalid request body, path or query parameter |
| 500 | `internal-error` | Unexpected server failure |
| 502 | `ml-contract-error` | ML request rejected or assessment invalid |
| 503 | `ml-unavailable` | ML service unavailable |
| 504 | `ml-timeout` | ML timeout or assessment deadline exceeded |
