#!/usr/bin/env bash
# The main workflow prepares a package, attests its manifest, then publishes.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
exec python3 "$here/publish_attested.py" "$@"
