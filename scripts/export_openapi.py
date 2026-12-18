"""Export standalone API descriptions without starting either service."""

import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def export_openapi(output_dir: Path = ROOT / "dist") -> None:
    sys.path.insert(0, str(ROOT / "src"))

    from fastapi.routing import APIRoute

    from ml_lifecycle.infrastructure.api import auth
    from ml_lifecycle.infrastructure.api.main import app as ml
    from moderation.infrastructure.api import deps
    from moderation.infrastructure.api.main import app as moderation
    from moderation.infrastructure.api.routers.uploads import _upload_user

    roles = {
        _upload_user: ["user"],
        deps.require_user: ["user"],
        deps.require_moderator: ["moderator"],
        deps.current_user: ["user", "moderator"],
        auth.current_role: ["user", "moderator", "service", "admin"],
        auth.current_admin: ["admin"],
        auth.current_service: ["service"],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, app in (("moderation", moderation), ("ml", ml)):
        # FastAPI caches its schema. Keep export-only annotations off the live app.
        spec = deepcopy(app.openapi())
        schemes = spec["components"].setdefault("securitySchemes", {})
        schemes["HTTPBearer"] = {"type": "http", "scheme": "bearer"}
        for route in app.routes:
            if not isinstance(route, APIRoute) or not route.include_in_schema:
                continue
            allowed = [
                role
                for dependency in route.dependant.dependencies
                for role in roles.get(dependency.call, [])
            ]
            for method in route.methods:
                operation = spec["paths"][route.path_format][method.lower()]
                operation["x-roles"] = allowed
                operation["security"] = [{"HTTPBearer": []}] if allowed else []
                # OpenAPI represents authorization and content type separately.
                params = [
                    p
                    for p in operation.pop("parameters", [])
                    if p["in"] != "header"
                    or p["name"].lower() not in {"authorization", "content-type"}
                ]
                for p in params:
                    if p["in"] == "header" and p["name"].lower() == "idempotency-key":
                        p.update(
                            required=True, schema={"type": "string", "format": "uuid"}
                        )
                if params:
                    operation["parameters"] = params
        path = output_dir / f"openapi.{name}.json"
        path.write_text(
            json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    export_openapi()
