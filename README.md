# CI workflows
Public CI infrastructure for one explicitly paired private software project. The authenticated source URL and read-only deploy key are repository secrets. The private project owns its trusted CI build recipe; no source is mirrored here.

## Running
Owner-only manual dispatch on main. Standard GitHub-hosted Linux and Windows jobs run unsigned builds and tests; no deployments, release signing or third-party credentials. Build and test output, logs and artifacts are encrypted with AES-256-GCM and RSA-OAEP before upload. No dependency caches or raw workflow artifacts containing private project data are published. The independent standard-runner verification workflow remains available.

## Security boundaries
Only a dedicated read-only clone credential is configured; never an account-wide personal access token. The clone credential is removed before the build step. GitHub-owned actions are pinned. There are no automatic pull-request or fork triggers for the encrypted build.

Public metadata (run status, runner OS, sizes and durations) remains public. The encrypted archive is downloadable but requires the recipient private key, which is held outside GitHub. The trusted source executes in plaintext in an ephemeral runner, and a malicious workflow or dependency could disclose it. Restrict repository write access to the owner and follow GitHub Actions terms for the associated project.

Decrypt the encrypted artifact on the recipient machine:

```sh
openssl cms -decrypt -binary -inform DER -in paired-ci-result.cms -recip result-recipient.pem -inkey result-private.pem -out result.tgz
tar -tzf result.tgz
```

## Reusable build profiles

The public controller remains dedicated to the currently paired project. Do not
use it as an arbitrary private-repository build service or grant it account-wide
access. For other private applications, use the private workflow template on a
project-scoped isolated self-hosted worker (or private hosted compute quota).
A reusable workflow executed by a private caller is billed to the caller.

The common contract is `ci/hosted-build.sh`: from the source root it runs trusted
tests/builds, writes selected deliverables and `summary.tsv` to `CI_OUTPUT_DIR`,
and returns nonzero on failure. `CI_RUNNER_OS` selects the platform;
`CI_TOOLKIT_DIR` refers to the reviewed shared toolkit. Existing custom scripts
continue to work unchanged. No signing, deployment, hardware interactions or
production secrets belong in these profiles.

| Profile | Starter target | SDK required on worker |
| --- | --- | --- |
| `go-dotnet` | Go Linux/Windows; .NET Windows | Go and .NET |
| `flutter-android` | Linux Flutter analyze/test/debug APK | Flutter, Java, Android SDK |
| `node` | Linux npm ci/test/build | Node, npm |
| `esp-idf` | Linux firmware binaries | activated ESP-IDF toolchain |
| `python` | Linux tests and wheel/sdist | Python, disposable venv |

Starter recipes, not automatically inferred project build paths. Review the
manifest against the project's lockfiles, SDK versions, entrypoints, outputs,
and required test coverage. `requires` describes SDK prerequisites; it does not
install them. Install pinned SDKs in the isolated worker image. Use only an
approved source revision and trusted dependencies. A debug APK is not a signed
release AAB. Native hardware tests remain a separate local qualification step.

From a reviewed checkout of this toolkit:

```sh
python3 scripts/profile.py init node --root /path/to/private/project --private-workflow
```

This safely creates `ci/profile.json`, `ci/hosted-build.sh`, and optionally a
manual owner-only private workflow pinned to the exact toolkit commit. It refuses
to overwrite existing files. The template expects a dedicated Linux worker
labeled `isolated-ci`; provision the required SDKs before enabling it. Use an
ephemeral job workspace, restrict runner registration to the project, and never
register a production host with access to unrelated workloads or credentials.
Remove the optional self-hosted workflow file if you prefer launching locally.
The private template uploads results to the calling **private repository** only.

### Owner-side encrypted build and retrieval

Run on the trusted recipient machine (Python 3.10+, authenticated GitHub CLI,
OpenSSL). The recipient certificate/private key must already be provisioned
locally. Neither is read into a public log or sent as plaintext; the private
key is never uploaded. Use an expected commit when testing a particular revision.

```sh
python3 scripts/ci.py --keydir /secure/recipient --out /secure/results build
# Resume or verify a completed run without starting another:
python3 scripts/ci.py --keydir /secure/recipient --out /secure/results fetch RUN_ID
```

The controller correlates the dispatch with an opaque random request ID, waits
for completion, downloads encrypted-only artifacts, authenticates CMS decryption,
checks matching source revisions and build status, and retains the ciphertext.
Plaintext is temporary unless `--keep-plaintext` is explicitly supplied. It
rejects missing/unexpected/duplicate archive members and unexpected commit IDs.
A public artifact's encryption protects its contents, not public run metadata.

The clone and encryption shell scripts are shared in `scripts/`, with the
current paired project workflow remaining fixed to authorized owner dispatch.
There is no public menu allowing arbitrary repository selection. No new access
keys or project pairings are created by the profile initializer.

## Trusted local controller: multiple repositories

`enroll.py` is an owner-side administrative tool, not a GitHub Actions job. On a
trusted local Linux controller with authenticated owner `gh`, Git and OpenSSH,
it inventories explicitly owned repositories, assigns one read-only deploy key
per private repository, verifies Git access, and writes a private registry. Public
repositories need no credential. It does not edit application files, workflow
settings, or the public paired workflow's secrets. Do not upload this registry,
private keys, or owner credentials to GitHub artifacts, workflow secrets or caches.
Review the scope before enrolling. For a single repository, use `one OWNER/REPO`
instead of `all`.

```sh
python3 scripts/enroll.py --owner YOUR_ACCOUNT --root "$HOME/.config/local-ci-controller" all
```

The directory and per-repository key directories are private (0700), keys and
registry 0600. Run `local-project.py` without the GitHub admin token, using the
repository-specific key for read operations. `check` verifies current remote
HEAD; `clone` creates a new destination, shallow, no submodule fetch or LFS
payload download. It refuses to overwrite and never executes project code.

```sh
python3 scripts/local-project.py --root "$HOME/.config/local-ci-controller" list
python3 scripts/local-project.py --root "$HOME/.config/local-ci-controller" check OWNER/REPO
python3 scripts/local-project.py --root "$HOME/.config/local-ci-controller" clone OWNER/REPO /path/to/new-checkout
```

The registry includes suggested build profiles, not tested project build recipes.
Use `profile.py init` after reviewing actual SDK and entrypoints. Isolate each
private build from the controller's administrative CLI credentials, key store,
production services and other source workspaces; the controller performs clone
before transferring the needed source into a dedicated worker. Remove access by
revoking the specific deploy key in that repository; never remove other keys.
Do not give unrelated private projects blanket access from a public hosted
workflow. For CI compute on those projects, use project-scoped private workflows
with hosted quota or isolated self-hosted workers as described above.

## Workflows in this repository

See [`AGENTS.md`](AGENTS.md) for the complete coding-agent operational guide and security checklist.

| Workflow | Purpose | Runner & pinned SDKs | Secrets namespace | Encrypted artifact |
| --- | --- | --- | --- | --- |
| `.github/workflows/encrypted-build.yml` | Paired Go/.NET project CI | `ubuntu-latest`, `windows-latest` (Go `1.26.0`, .NET `10.0.x`) | `CODE_*`, `CLONE_KNOWN_HOSTS`, `RESULT_RECIPIENT_CERT` | `encrypted-ci-result-<OS>` |
| `.github/workflows/encrypted-novel-build.yml` | Paired Node static-export CI | `ubuntu-latest` (Node `22.24.0`, npm `10.9.9`, `GZIP=-1`) | `NOVEL_*` | `encrypted-novel-ci-result-Linux` |
| `.github/workflows/runner-check.yml` | Standard runner health check | `ubuntu-latest` | None | None |

### Encrypted Node workflow (`encrypted-novel-build.yml`)

Runs owner-only manual dispatch on `main` using its own isolated `NOVEL_*`
secrets (never touching the Go/.NET pairing secrets), pinned `actions/setup-node`
with `package-manager-cache: false`, and fast compression (`GZIP=-1`):

- `request_id` (optional): opaque random token to correlate the dispatched run.
- `artifact_mode` (`full` | `slim`, default `full`):
  - `full`: packages the complete `bin/out/` static export alongside `out.sha256`, `out-manifest.json`, `source-commit.txt`, and `summary.tsv`.
  - `slim`: always runs the full release gate and writes the complete `out.sha256` manifest covering every exported file, then omits immutable pinned bulk asset directories from `bin/out/` so the encrypted artifact shrinks by ~85–90%. The trusted deployment host verifies all omitted files against live hashes via `sha256sum -c` before activation and fails closed if any omitted file differs.
- Keep all deployment SSH keys, recipient private keys, and CDN/purge credentials strictly off GitHub. On the paired Node project checkout, use `node scripts/ci-release.mjs doctor` followed by `npm run release:ci` to dispatch, download, decrypt, verify checksums, and delta-deploy reproducibly in one command.