# Coding Agent Guide — `esaesa/ci-workflows`

This repository is **PUBLIC**. Follow these rules before editing, dispatching, or adding workflows.

## Hard security boundaries

1. **Never commit or print secrets or private infrastructure details:** no private keys, deploy keys, tokens, recipient private keys, internal server hostnames/IPs, or private application source.
2. **Keep paired projects strictly isolated:**
   - `.github/workflows/encrypted-build.yml` owns `CODE_DEPLOY_KEY`, `CODE_SSH_URL`, `CLONE_KNOWN_HOSTS`, and `RESULT_RECIPIENT_CERT` (Go/.NET paired project). **Never overwrite or reuse these secrets for another project.**
   - `.github/workflows/encrypted-novel-build.yml` owns `NOVEL_CODE_DEPLOY_KEY`, `NOVEL_CODE_SSH_URL`, `NOVEL_CLONE_KNOWN_HOSTS`, `NOVEL_RESULT_RECIPIENT_CERT`, and `NOVEL_RECAPTCHA_SITE_KEY` (Node static-export project).
   - Never grant an account-wide PAT; every paired repo uses a dedicated **read-only** deploy key (`read_only: true`).
3. **No automatic triggers and no plaintext artifacts/caches:**
   - Every paired build workflow must be manual `workflow_dispatch` only, gated by `github.repository == 'esaesa/ci-workflows' && github.ref == 'refs/heads/main' && github.actor == github.repository_owner && github.triggering_actor == github.repository_owner`.
   - Pin every third-party GitHub Action to a full 40-character commit SHA.
   - Disable GitHub Actions dependency caches (`cache: false` / `package-manager-cache: false`) so private dependency metadata never persists in public caches.
   - Upload **only** CMS-encrypted archives (`paired-ci-result.cms`, AES-256-GCM + RSA-OAEP, 1-day retention).

## Workflows

| Workflow | Runner / SDKs | Secrets namespace | Encrypted artifact |
| --- | --- | --- | --- |
| `.github/workflows/encrypted-build.yml` | `ubuntu-latest`, `windows-latest` (Go 1.26.0, .NET 10.0.x) | `CODE_*`, `CLONE_KNOWN_HOSTS`, `RESULT_RECIPIENT_CERT` | `encrypted-ci-result-<OS>` |
| `.github/workflows/encrypted-novel-build.yml` | `ubuntu-latest` (Node 22.24.0, npm 10.9.9, `GZIP=-1`) | `NOVEL_*` | `encrypted-novel-ci-result-Linux` |
| `.github/workflows/runner-check.yml` | `ubuntu-latest` (health check) | None | None |

## Private project build contract (`ci/hosted-build.sh` + `ci/profile.json`)

Shared scripts (`scripts/paired-clone.sh`, `scripts/paired-build.sh`, `scripts/profile.py`) invoke each paired repository's own `./ci/hosted-build.sh`:

- `scripts/paired-clone.sh` clones `main` (`--depth 1`) using the read-only deploy key and deletes `clone.key` on exit before any project code executes.
- `scripts/paired-build.sh` records `source-commit.txt`, strips `GITHUB_*` / `ACTIONS_*` tokens from the environment, runs `bash ./ci/hosted-build.sh` with `CI_TOOLKIT_DIR`, `CI_OUTPUT_DIR`, and `CI_RUNNER_OS`, writes `build-ok.txt`, archives `results/` into `result.tgz` (respecting `GZIP=-1` when set), and encrypts `result.tgz` to `paired-ci-result.cms`.
- `scripts/profile.py` enforces manifest `schema: 1` with allowed platform keys `requires`, `steps` (`name`, `argv`, optional `cwd`/`timeout`), and `artifacts` (`from`, `to`), refusing path traversal and symlinks.

### `encrypted-novel-build.yml` inputs and outputs

- Inputs:
  - `request_id` (optional opaque correlation ID, e.g. 32 hex chars).
  - `artifact_mode`: `full` (default, ships complete `bin/out`) or `slim` (omits immutable pinned bulk directories from `bin/out` while keeping **every** file's SHA-256 in `out.sha256` for manifest-delta verification on the deployment target).
- Encrypted `result.tgz` contents:
  - `source-commit.txt` — exact 40-char git SHA built.
  - `build-ok.txt` — `true` or `false`.
  - `summary.tsv` — per-step pass/fail summary from `scripts/profile.py`.
  - `out.sha256` — complete sorted SHA-256 manifest of all exported files.
  - `out-manifest.json` — schema, `source_commit`, `node_version`, `npm_version`, `artifact_mode`, `omitted_prefixes`, `file_count`.
  - `bin/out/` — exported static files (complete in `full` mode; delta-ready subset in `slim` mode).
  - `build.log`, `clone.log` — encrypted diagnostic logs.

## Decrypting and verifying locally

```sh
openssl cms -decrypt -binary -inform DER \
  -in paired-ci-result.cms \
  -recip result-recipient.pem \
  -inkey result-private.pem \
  -out result.tgz
mkdir -p extracted && tar -xzf result.tgz -C extracted
cat extracted/source-commit.txt extracted/build-ok.txt extracted/summary.tsv
# In full mode, verify every exported file:
(cd extracted/bin/out && sha256sum -c ../../out.sha256)
```

For the Node static-export project, prefer its tracked single-command orchestrator (`node scripts/ci-release.mjs doctor` then `npm run release:ci`) rather than hand-running `curl`/`openssl`/`tar` commands.

## Verifying changes to this toolkit

Run the unit test suite before committing changes to `scripts/` or `profiles/`:

```sh
python3 -m unittest discover -s tests -v
```