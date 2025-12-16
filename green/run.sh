#!/usr/bin/env bash
set -euo pipefail

# If the controller provided AGENT_URL, default PUBLIC_AGENT_URL to it so the
# agent card advertises a reachable public URL (includes the generated agent_id).
if [[ -z "${PUBLIC_AGENT_URL:-}" && -n "${AGENT_URL:-}" ]]; then
  export PUBLIC_AGENT_URL="$AGENT_URL"
fi

python main.py

