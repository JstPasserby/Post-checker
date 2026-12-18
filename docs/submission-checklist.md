# Submission checklist

## Branch and scope

The submission branch is `dev` on `origin`. GitHub's default branch at review time was `main`. Select `dev` when sharing a review link. The [README](../README.md#fresh-clone-and-first-run) clones the submission branch explicitly.

During the T10 review, 25 paths were staged and several had newer working copies. One was the 10,346,913-byte `data/civil_comments_50k.parquet`. T11 removed that path from the index and preserved the original local file. Its digest is in the [text card](models/text.md#data-and-labels). The submission includes the small synthetic test CSV, bundle configuration fixtures, dashboard sample image and aggregate `frontend/experiments.json`.

Keep raw data, uploads, weights, registry databases, virtual environments, generated OpenAPI files, logs and local credentials outside Git. The sample settings in `.env.example` are for local development. Keep the generated `.env.demo.local` private alongside the existing demo volumes. Avoid printing expanded Compose configuration during a presentation.

## Read-only checks before sharing

Run these commands from the repository root. Review filenames and sizes. Keep tests, source and the published schemas even if they describe data or models.

```sh
git status --short --branch --untracked-files=all
git remote
git log --oneline origin/dev..HEAD
git diff --stat origin/dev...HEAD
git diff --check origin/dev...HEAD
git ls-tree -rl HEAD | sort -k4nr | head
git ls-files -- data/ artifacts/ uploads/ .env .env.demo.local
git check-ignore data/civil_comments_50k.parquet .env.demo.local artifacts/registry.sqlite dist/openapi.ml.json
git ls-remote origin refs/heads/dev
git rev-parse origin/dev
git rev-list --left-right --count origin/dev...HEAD
```

Expect a clean working tree and no tracked private paths. Compare the live remote hash with the local tracking ref. If they differ, fetch and review the remote changes before proceeding. The first count is remote-only commits. Zero means the current tracking tip is an ancestor of the local branch. Never force an update over unreviewed work.

## Reproduction

1. Follow the [fresh clone](../README.md#fresh-clone-and-first-run) instructions on an available machine. The stub demo needs no local weights, database or private dataset.
2. Use the [local test instructions](../README.md#local-development) with a disposable PostgreSQL database. Run the [isolated E2E suite](../README.md#university-acceptance) separately. Avoid concurrent real-model processes on a low-memory host.
3. For real inference, provision the original artifacts and verify the four fusion tags. The [acceptance report](project-evaluation.md) records the original T10 measurements. Newly trained candidates will have different versions and potentially different results.

## GitHub verification after a separately authorized push

Open [Actions → CI](https://github.com/JstPasserby/Post-checker/actions/workflows/ci.yml), select branch `dev` and match the push run to `git rev-parse HEAD`. In the `ci` job check PostgreSQL startup, Python 3.12 CPU installation, both Ruff steps, pytest, the published schema diff and OpenAPI generation. If a step fails, inspect its log before changing the code. Local checks cannot confirm branch permissions, hosted runner status or a particular future run.

The [workflow](../.github/workflows/ci.yml) runs on pushes and pull requests. It uses an isolated PostgreSQL 16 service, offline test fixtures and CPU PyTorch. The pretrained CLIP smoke test and real Compose demo remain separate. There is no deployment job.
