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
