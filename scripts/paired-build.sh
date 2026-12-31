#!/usr/bin/env bash
set -euo pipefail
umask 077
temp_root="$RUNNER_TEMP"
output="$GITHUB_OUTPUT"
if [[ "$RUNNER_OS" == Windows ]]; then
  temp_root=$(cygpath -u "$temp_root")
  output=$(cygpath -u "$output")
fi
toolkit=$(cd "$(dirname "$0")/.." && pwd)
work="$temp_root/paired-ci-work"
trap 'rm -rf -- "$work"' EXIT
ok=false
if [[ "$CLONE_OK" == true ]]; then
  git -C "$work/source" rev-parse HEAD > "$work/results/source-commit.txt"
  if (cd "$work/source" && env -u GITHUB_ENV -u GITHUB_OUTPUT -u GITHUB_PATH -u GITHUB_STATE -u GITHUB_STEP_SUMMARY -u GITHUB_TOKEN -u ACTIONS_RUNTIME_TOKEN -u ACTIONS_ID_TOKEN_REQUEST_TOKEN CI_TOOLKIT_DIR="$toolkit" CI_OUTPUT_DIR="$work/results" CI_RUNNER_OS="$RUNNER_OS" bash ./ci/hosted-build.sh) > "$work/results/build.log" 2>&1; then
    ok=true
  fi
fi
printf '%s\n' "$ok" > "$work/results/build-ok.txt"
tar -C "$work/results" -czf "$work/result.tgz" .
if ! openssl cms -encrypt -binary -aes-256-gcm -in "$work/result.tgz" -outform DER -out "$temp_root/paired-ci-result.cms" -recip "$work/recipient.pem" -keyopt rsa_padding_mode:oaep -keyopt rsa_oaep_md:sha256 > "$work/crypto.log" 2>&1; then
  rm -f -- "$temp_root/paired-ci-result.cms"
  echo "Encryption failed; no artifacts will be uploaded."
  exit 1
fi
echo "encrypted=true" >> "$output"
echo "build_ok=$ok" >> "$output"
echo "Build output and logs have been encrypted."
