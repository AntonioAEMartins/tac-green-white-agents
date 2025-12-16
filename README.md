# TheAgentCompany Benchmark - Green/White Agent Implementation

**Final Version - December 2025**

A production-ready implementation of the Green/White agent architecture for TheAgentCompany benchmark tasks.

## Installation

**Requirements:** Python 3.13+ (required by `earthshaker` which provides `agentbeats`)

### Setup Virtual Environments

```bash
# Create and setup Green Agent venv
cd green
python3.13 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install earthshaker  # Provides the 'agentbeats' CLI
deactivate
cd ..

# Create and setup White Agent venv
cd white
python3.13 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install earthshaker  # Provides the 'agentbeats' CLI
deactivate
cd ..
```

### Verify Installation

```bash
# Check Green Agent
source green/venv/bin/activate && agentbeats --help && deactivate

# Check White Agent
source white/venv/bin/activate && agentbeats --help && deactivate
```

You should see the agentbeats CLI help with `serve` and `run_ctrl` commands.

## Quick Start

```bash
# Terminal 1: Start Green Agent
./start_green.sh

# Terminal 2: Start White Agent
./start_white.sh

# Terminal 3: Run all tasks
python run_pm_task.py --all --report
```

That's it! Agent IDs are auto-discovered - no manual configuration needed.

## Validated Tasks (6 PM Tasks - 100% Pass Rate)

| Task | Checkpoints | Description |
|------|-------------|-------------|
| `pm-send-hello-message` | 5 | Send hello message to #general with emoji and @here |
| `pm-add-new-moderator` | 3 | Add user to channel and set as moderator |
| `pm-change-channel-ownership` | 3 | Change channel ownership |
| `pm-create-channel-message` | 3 | Create channel, add user, send welcome message |
| `pm-create-channel-message-medium` | 6 | Create 2 channels with multiple users and messages |
| `pm-create-channel-new-leader` | 3 | Create channel and set user as leader |

**Total: 23/23 checkpoints (100%)**

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        Task Runner                               │
│                    (run_pm_task.py)                             │
└─────────────────────┬───────────────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                     Green Agent (Port 8010)                      │
│  - Receives task requests                                        │
│  - Orchestrates Docker containers                                │
│  - Routes tasks to White Agent                                   │
└─────────────────────┬───────────────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                     White Agent (Port 8011)                      │
│  - Executes tasks using LLM (GPT-5.2)                           │
│  - Interacts with services (RocketChat, GitLab, Plane, etc.)    │
│  - Uses ReAct-style planning loop                               │
└─────────────────────┬───────────────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                     Services                                     │
│  - RocketChat (port 3000)                                       │
│  - GitLab (port 8929)                                           │
│  - Plane (port 8091)                                            │
│  - ownCloud (port 8092)                                         │
└─────────────────────────────────────────────────────────────────┘
```

## Directory Structure

```
tac-agents-final/
├── README.md                  # This file
├── start_green.sh            # Start Green Agent (API key pre-configured)
├── start_white.sh            # Start White Agent (API key pre-configured)
├── run_pm_task.py            # Main task runner CLI
├── validate_all_tasks.py     # Full validation script
├── green/                    # Green Agent (Orchestrator)
│   ├── main.py              # Green agent implementation
│   ├── .ab/agents/          # Auto-created agent ID (after startup)
│   └── venv/                # Python virtual environment
├── white/                    # White Agent (Executor)
│   ├── main.py              # White agent implementation
│   ├── .ab/agents/          # Auto-created agent ID (after startup)
│   └── venv/                # Python virtual environment
├── pm_tasks/                 # PM Tasks module
│   ├── __init__.py          # Module exports
│   ├── base.py              # Base classes and utilities
│   ├── services.py          # Service verifiers (RocketChat, etc.)
│   └── tasks/               # Individual task handlers (6 files)
├── reports/                  # Generated test reports
└── docs/tasks/              # Task specifications from TheAgentCompany
```

## Usage

### Running Tasks

```bash
# List available tasks
python run_pm_task.py --list

# Run a single task with report
python run_pm_task.py --task pm-send-hello-message --mode full --report

# Run all tasks with reports
python run_pm_task.py --all --report

# Full validation (runs all tasks and validates against original evaluators)
python validate_all_tasks.py
```

### Execution Modes

| Mode | Description |
|------|-------------|
| `full` | Complete flow: Green Agent → Docker → White Agent → Services |
| `direct` | Bypass Green Agent, send directly to White Agent |
| `verify` | Verification only - check service state without running agents |

## Auto-Discovery

The task runner automatically discovers agent IDs from the `.ab/agents/` folders:

1. When agents start, they create `.ab/agents/{uuid}/` directories
2. The runner scans these folders to find the current agent IDs
3. No manual configuration required

If you need to reset agent IDs, simply delete the `.ab` folders and restart the agents.

## White Agent Actions

The White Agent supports the following RocketChat actions:

| Action | Description |
|--------|-------------|
| `rocketchat_send_dm` | Send direct message |
| `rocketchat_send_channel_message` | Send message to channel |
| `rocketchat_create_channel` | Create new channel |
| `rocketchat_list_channels` | List public channels |
| `rocketchat_get_channel_info` | Get channel details |
| `rocketchat_add_user_to_channel` | Add user to channel |
| `rocketchat_set_moderator` | Set user as channel moderator |
| `rocketchat_set_owner` | Set user as channel owner |
| `rocketchat_set_leader` | Set user as channel leader |
| `rocketchat_search_users` | Search users by name |

Additional actions for GitLab, Plane, and ownCloud are also available.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `HOST` | `0.0.0.0` | Agent host address |
| `PORT` | `8010`/`8011` | Agent port |
| `OPENAI_API_KEY` | Pre-configured | OpenAI API key |
| `LLM_MODEL` | `gpt-5.2` | LLM model to use |
| `MAX_ITERATIONS` | `25` | Max planning iterations |
| `TAC_HOST` | `the-agent-company.com` | Services host |

## Service Requirements

The following services must be running on `the-agent-company.com`:

| Service | Port | Credentials |
|---------|------|-------------|
| RocketChat | 3000 | theagentcompany / theagentcompany |
| GitLab | 8929 | theagentcompany / theagentcompany |
| Plane | 8091 | theagentcompany / theagentcompany |
| ownCloud | 8092 | theagentcompany / theagentcompany |

## Report Format

Reports are generated in Markdown format with:
- Task summary and score
- Checkpoint results table
- Execution timeline
- White Agent planning steps (LLM iterations)
- Green Agent response
- Raw debug logs

Example: `reports/report_pm-send-hello-message_20251216_053023.md`

## Troubleshooting

### Agents not responding
```bash
# Check if agents are running
curl http://localhost:8010/.well-known/agent-card.json
curl http://localhost:8011/.well-known/agent-card.json
```

### Task not found errors
Ensure the agents are started from this directory (not from a different location).

### Reset agent state
```bash
rm -rf green/.ab white/.ab
./start_green.sh  # Restart agents
./start_white.sh
```

---

*Last validated: December 16, 2025 - 23/23 checkpoints (100%)*
