"""
PM Tasks Package - Modular task handlers for TheAgentCompany benchmark.

This package provides:
- PMTaskRunner: Base class for all task handlers
- Service verifiers: RocketChat, Plane, GitLab, ownCloud
- Individual task handlers in pm_tasks.tasks module
- Task discovery and orchestration utilities
"""

from pm_tasks.base import (
    PMTaskRunner,
    RunContext,
    ExecutionStep,
    AgentLog,
    CheckpointResult,
    get_agent_urls,
    check_agent,
    generate_report,
    save_report,
    parse_white_agent_logs,
    clear_debug_log,
    ROCKETCHAT_URL,
    PLANE_URL,
    GITLAB_URL,
    OWNCLOUD_URL,
    GREEN_PORT,
    WHITE_PORT,
    TASKS_BASE_PATH,
    REPORTS_DIR,
)

from pm_tasks.services import (
    RocketChatVerifier,
    PlaneVerifier,
    GitLabVerifier,
    OwnCloudVerifier,
)


def discover_tasks():
    """
    Discover all available PM task handlers.
    
    Returns:
        Dict[str, Type[PMTaskRunner]]: Mapping of task names to handler classes.
    """
    from pm_tasks.tasks import get_all_task_handlers
    return get_all_task_handlers()


__all__ = [
    # Base classes
    "PMTaskRunner",
    "RunContext",
    "ExecutionStep",
    "AgentLog",
    "CheckpointResult",
    # Utilities
    "get_agent_urls",
    "check_agent",
    "generate_report",
    "save_report",
    "parse_white_agent_logs",
    "clear_debug_log",
    "discover_tasks",
    # Service verifiers
    "RocketChatVerifier",
    "PlaneVerifier",
    "GitLabVerifier",
    "OwnCloudVerifier",
    # Constants
    "ROCKETCHAT_URL",
    "PLANE_URL",
    "GITLAB_URL",
    "OWNCLOUD_URL",
    "GREEN_PORT",
    "WHITE_PORT",
    "TASKS_BASE_PATH",
    "REPORTS_DIR",
]
