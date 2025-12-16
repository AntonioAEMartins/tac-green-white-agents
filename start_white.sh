#!/bin/bash
# Start White Agent (Executor)
# Port: 8011

cd "$(dirname "$0")/white"
source venv/bin/activate

export HOST=${HOST:-0.0.0.0}
export PORT=${PORT:-8011}
export HTTPS_ENABLED=true
export CLOUDRUN_HOST=beer-surfing-poet-muscle.trycloudflare.com
echo "Starting White Agent on $HOST:$PORT..."
agentbeats run_ctrl
