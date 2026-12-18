import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"


def write_schema(schema: dict, output: pathlib.Path) -> None:
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    contents = (json.dumps(schema, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if not output.exists() or output.read_bytes() != contents:
        output.write_bytes(contents)


def write_assessment_schema(schema: dict, output: pathlib.Path) -> None:
    # Pydantic versions differ on whether whole-number float bounds retain .0.
    score = schema["$defs"]["Signal"]["properties"]["score"]
    for bound in ("minimum", "maximum"):
        if bound in score:
            score[bound] = float(score[bound])
    write_schema(schema, output)


def main() -> None:
    sys.path.insert(0, str(ROOT / "src"))

    from ml_lifecycle.infrastructure.api.schemas import AssessResponse
    from moderation.infrastructure.export.schemas import FeedbackExportBatch

    parser = argparse.ArgumentParser(description="Export the v1 JSON schemas")
    parser.add_argument("--output", type=pathlib.Path, help="Assessment schema path")
    parser.add_argument("--feedback-output", type=pathlib.Path)
    args = parser.parse_args()
    # Explicit paths export only the requested schemas, e.g. into a test directory.
    if args.output or not args.feedback_output:
        write_assessment_schema(
            AssessResponse.model_json_schema(),
            args.output or CONTRACTS / "assess.v1.schema.json",
        )
    if args.feedback_output or not args.output:
        write_schema(
            FeedbackExportBatch.model_json_schema(),
            args.feedback_output or CONTRACTS / "feedback_export.v1.schema.json",
        )


if __name__ == "__main__":
    main()
