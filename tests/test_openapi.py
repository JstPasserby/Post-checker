import json
from pathlib import Path

ALL_ROLES = {"user", "moderator", "service", "admin"}
PROBES = {
    ("get", "/v1/health"): (200, set()),
    ("get", "/v1/ready"): (200, set()),
}
ENDPOINTS = {
    "moderation": {
        **PROBES,
        ("post", "/v1/uploads"): (201, {"user"}),
        ("post", "/v1/posts"): (201, {"user"}),
        ("get", "/v1/cases"): (200, {"user", "moderator"}),
        ("get", "/v1/cases/{case_id}"): (200, {"user", "moderator"}),
        ("post", "/v1/feedback"): (201, {"moderator"}),
    },
    "ml": {
        **PROBES,
        ("post", "/v1/assess"): (200, set()),
        ("post", "/v1/ingest/feedback"): (202, {"service"}),
        ("get", "/v1/models"): (200, ALL_ROLES),
        ("get", "/v1/model-info"): (200, ALL_ROLES),
        ("post", "/v1/models/{version}/promote"): (200, {"admin"}),
        ("post", "/v1/models/{version}/retire"): (200, {"admin"}),
    },
}


def test_exported_operations_match_readme(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    from export_openapi import export_openapi

    export_openapi(tmp_path)
    for service, expected in ENDPOINTS.items():
        spec = json.loads((tmp_path / f"openapi.{service}.json").read_text())
        scheme = spec["components"]["securitySchemes"]["HTTPBearer"]
        assert scheme == {"type": "http", "scheme": "bearer"}
        operations = {
            (method, path): operation
            for path, methods in spec["paths"].items()
            for method, operation in methods.items()
        }
        assert operations.keys() == expected.keys()
        for key, (status, roles) in expected.items():
            operation = operations[key]
            assert str(status) in operation["responses"], key
            assert set(operation["x-roles"]) == roles, key
            assert operation["security"] == ([{"HTTPBearer": []}] if roles else []), key
