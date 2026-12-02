#!/usr/bin/env bash
# check.sh — run Curator's lint and unit tests in Docker.
#
#   scripts/check.sh                          pylint (errors) + all unit tests
#   scripts/check.sh lint                     full pylint (.pylintrc rules) on src/curator and scripts
#   scripts/check.sh lint src/curator/web     full pylint on just those paths
#   scripts/check.sh pytest -k tab            any other command, in the test image
#   scripts/check.sh pytest tests/unit/test_fieldkit.py
#
# This is the same thing the GitHub Actions workflow runs
# (.github/workflows/tests.yml). Nothing to install except Docker.
# See tests/README.md.

set -euo pipefail

cd "$(dirname "$0")/.."

# Builds the test image on first use, and again whenever pyproject.toml or the
# Dockerfile change; src/, tests/, scripts/ and .pylintrc are mounted, so edits need no rebuild.
docker compose build test

# "lint" [paths]: the full pylint rules from .pylintrc (style as well as
# errors) on the given paths, or on src/curator and scripts when none are given.
if [ "${1:-}" = "lint" ]; then
    shift
    if [ "$#" -eq 0 ]; then
        set -- src/curator scripts
    fi
    set -- pylint "$@"
fi

# No arguments: the image's default command (pylint errors only, then pytest).
# With arguments: run them in the test image instead.
docker compose run --rm test "$@"
