#!/usr/bin/env bash
set -euo pipefail
umask 077
temp_root="$RUNNER_TEMP"
output="$GITHUB_OUTPUT"
if [[ "$RUNNER_OS" == Windows ]]; then
  temp_root=$(cygpath -u "$temp_root")
  output=$(cygpath -u "$output")
fi
work="$temp_root/paired-ci-work"
mkdir "$work"
mkdir "$work/results"
trap 'rm -f -- "$work/clone.key"' EXIT
if [[ -z "$CODE_DEPLOY_KEY" || -z "$CODE_SSH_URL" || -z "$CLONE_KNOWN_HOSTS" || -z "$RESULT_RECIPIENT_CERT" ]]; then
  echo "Pairing secrets missing; refusing to clone."
  exit 1
fi
printf '%s\n' "$CODE_DEPLOY_KEY" > "$work/clone.key"
printf '%s\n' "$CLONE_KNOWN_HOSTS" > "$work/known_hosts"
printf '%s\n' "$RESULT_RECIPIENT_CERT" > "$work/recipient.pem"
chmod 600 "$work/clone.key"
ok=false
if GIT_SSH_COMMAND="ssh -F /dev/null -i $work/clone.key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$work/known_hosts -o BatchMode=yes" git clone --depth 1 --single-branch --branch main -- "$CODE_SSH_URL" "$work/source" > "$work/results/clone.log" 2>&1; then
  ok=true
fi
echo "ok=$ok" >> "$output"
echo "Clone details will be included only in the encrypted result."
