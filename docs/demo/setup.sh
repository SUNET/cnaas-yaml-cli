#!/bin/bash
# Prepare a throwaway settings repo for recording the demo (docs/demo/demo.tape).
# Uses the test fixtures, so no real hostnames or addresses end up in the video.
#
#   docs/demo/setup.sh        (run from the cnaas-yaml-cli checkout)
set -e

SRC=$(cd "$(dirname "$0")/../.." && pwd)
DEMO=/tmp/cnaas-demo

rm -rf "$DEMO"
mkdir -p "$DEMO"
cp -r "$SRC/tests/fixtures/repo" "$DEMO/settings"
cd "$DEMO/settings"
git init -q -b main
git add -A
git -c user.name=demo -c user.email=demo@example.com -c commit.gpgsign=false commit -q -m "Initial settings"
git config user.name demo
git config user.email demo@example.com
git config commit.gpgsign false
# don't ask about the pre-commit hook during the recording
git config cnaas-yaml-cli.hook declined

echo "Demo repo ready in $DEMO/settings"
echo "Run cnaas-yaml-cli there once before recording, so the datamodel is already downloaded."
