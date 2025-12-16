#!/bin/bash
# Start Green Agent (Orchestrator)
# Port: 8010

cd "$(dirname "$0")/green"
source venv/bin/activate

export HOST=${HOST:-0.0.0.0}
export PORT=${PORT:-8010}
export HTTPS_ENABLED=true
export CLOUDRUN_HOST=bobby-msgid-respected-trim.trycloudflare.com
echo "Starting Green Agent on $HOST:$PORT..."
agentbeats run_ctrl
