#!/bin/sh
# EXAMPLE for a private project. Never run by this repository, and not tested against GitHub.
# To be run inside a virtual machine that is destroyed after one job. Read README.md first.
#
# RUNNER_URL    https://github.com/OWNER/PRIVATE-REPOSITORY
# RUNNER_TOKEN  a registration token, valid for one hour; pass it in from outside and store it nowhere
set -eu
: "${RUNNER_URL:?}" "${RUNNER_TOKEN:?}"
[ "$(id -u)" -ne 0 ] || { echo "do not run the runner as root" >&2; exit 1; }

version=2.339.1
sha256=54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f
archive="actions-runner-linux-x64-$version.tar.gz"

mkdir runner && cd runner
curl --fail --silent --show-error --location --output "$archive" \
  "https://github.com/actions/runner/releases/download/v$version/$archive"
echo "$sha256  $archive" | sha256sum --check --strict
tar xzf "$archive"

# --ephemeral: one job, then the registration is gone. No service is installed.
./config.sh --unattended --ephemeral --disableupdate --url "$RUNNER_URL" --token "$RUNNER_TOKEN" \
  --name "uag-$(hostname)-$$" --labels uag-isolated --no-default-labels
unset RUNNER_TOKEN
exec ./run.sh
