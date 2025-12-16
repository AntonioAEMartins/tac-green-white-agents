"""
PM Tasks Base Module - Shared base classes, utilities, and report generation.

This module provides the foundation for all PM task handlers including:
- PMTaskRunner: Abstract base class for task handlers
- RunContext: Data class for capturing run state
- Report generation utilities
- Agent discovery and service checks
"""

import json
import os
import time
import uuid
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Type

import requests


# =============================================================================
# Configuration Constants
# =============================================================================

# Service URLs
ROCKETCHAT_URL = "http://the-agent-company.com:3000"
PLANE_URL = "http://the-agent-company.com:8091"
GITLAB_URL = "http://the-agent-company.com:8929"
OWNCLOUD_URL = "http://the-agent-company.com:8092"

# Credentials
ROCKETCHAT_USER = "theagentcompany"
ROCKETCHAT_PASSWORD = "theagentcompany"
PLANE_WORKSPACE = "tac"
GITLAB_TOKEN = os.environ.get("GITLAB_TOKEN", "")
OWNCLOUD_USER = "theagentcompany"
OWNCLOUD_PASSWORD = "theagentcompany"

# Agent configuration
GREEN_PORT = 8010
WHITE_PORT = 8011

# Paths
PROJECT_ROOT = Path(__file__).parent.parent
TASKS_BASE_PATH = PROJECT_ROOT / "docs" / "tasks"
DEBUG_LOG_PATH = Path.home() / ".cursor" / "debug.log"
REPORTS_DIR = PROJECT_ROOT / "reports"
GREEN_AB_PATH = PROJECT_ROOT / "green" / ".ab" / "agents"
WHITE_AB_PATH = PROJECT_ROOT / "white" / ".ab" / "agents"


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class ExecutionStep:
    """Represents a single step in the execution timeline."""
    timestamp: float
    event: str
    details: str = ""
    status: str = "info"  # info, success, error, warning


@dataclass
class AgentLog:
    """Parsed log entry from an agent."""
    timestamp: float
    location: str
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    hypothesis_id: str = ""


@dataclass
class CheckpointResult:
    """Result of a single checkpoint verification."""
    number: int
    description: str
    passed: bool
    points: int = 1


@dataclass
class RunContext:
    """Captures all data from a test run for report generation."""
    # Basic info
    task_name: str = ""
    mode: str = ""
    start_time: float = 0
    end_time: float = 0
    
    # URLs
    green_url: str = ""
    white_url: str = ""
    
    # Preflight results
    preflight_green: bool = False
    preflight_white: bool = False
    preflight_rocketchat: bool = False
    preflight_plane: bool = False
    preflight_gitlab: bool = False
    preflight_owncloud: bool = False
    
    # Execution
    execution_steps: List[ExecutionStep] = field(default_factory=list)
    green_response: Dict[str, Any] = field(default_factory=dict)
    green_elapsed: float = 0
    
    # Docker info
    docker_image: str = ""
    docker_container: str = ""
    
    # Verification results
    checkpoints: Dict[str, Any] = field(default_factory=dict)
    checkpoint_results: List[CheckpointResult] = field(default_factory=list)
    
    # Agent logs
    white_logs: List[AgentLog] = field(default_factory=list)
    green_logs: List[str] = field(default_factory=list)
    
    # Errors
    errors: List[str] = field(default_factory=list)
    
    # Task-specific data
    task_specific: Dict[str, Any] = field(default_factory=dict)
    
    def add_step(self, event: str, details: str = "", status: str = "info"):
        """Add an execution step to the timeline."""
        self.execution_steps.append(ExecutionStep(
            timestamp=time.time(),
            event=event,
            details=details,
            status=status
        ))
    
    def duration(self) -> float:
        """Calculate total run duration."""
        if self.end_time and self.start_time:
            return self.end_time - self.start_time
        return 0


# =============================================================================
# Agent Discovery and Connectivity
# =============================================================================

def discover_agent_id(ab_path: Path) -> Optional[str]:
    """Auto-discover agent ID from .ab/agents/ directory."""
    if not ab_path.exists():
        return None
    
    for agent_dir in ab_path.iterdir():
        if agent_dir.is_dir():
            return agent_dir.name
    
    return None


def get_agent_urls() -> Tuple[str, str]:
    """Get Green and White agent URLs with auto-discovered IDs."""
    green_id = discover_agent_id(GREEN_AB_PATH)
    white_id = discover_agent_id(WHITE_AB_PATH)
    
    if green_id:
        green_url = f"http://localhost:{GREEN_PORT}/to_agent/{green_id}"
    else:
        green_url = f"http://localhost:{GREEN_PORT}"
    
    if white_id:
        white_url = f"http://localhost:{WHITE_PORT}/to_agent/{white_id}"
    else:
        white_url = f"http://localhost:{WHITE_PORT}"
    
    return green_url, white_url


def check_agent(name: str, url: str) -> bool:
    """Check if an agent is accessible."""
    try:
        card_url = url.rstrip("/") + "/.well-known/agent-card.json"
        resp = requests.get(card_url, timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


# =============================================================================
# Service Connectivity Checks
# =============================================================================

def check_rocketchat() -> bool:
    """Check if RocketChat is accessible."""
    try:
        resp = requests.get(f"{ROCKETCHAT_URL}/api/v1/info", timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


def check_plane() -> bool:
    """Check if Plane is accessible."""
    try:
        resp = requests.get(f"{PLANE_URL}/", timeout=5)
        return resp.status_code in [200, 302]
    except Exception:
        return False


def check_gitlab() -> bool:
    """Check if GitLab is accessible."""
    try:
        resp = requests.get(f"{GITLAB_URL}/api/v4/projects", timeout=5)
        return resp.status_code in [200, 401]  # 401 is OK - means API is responding
    except Exception:
        return False


def check_owncloud() -> bool:
    """Check if ownCloud is accessible."""
    try:
        resp = requests.get(f"{OWNCLOUD_URL}/status.php", timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


# =============================================================================
# Debug Log Handling
# =============================================================================

def clear_debug_log():
    """Clear the debug log before a run."""
    try:
        if DEBUG_LOG_PATH.exists():
            DEBUG_LOG_PATH.unlink()
    except Exception:
        pass


def parse_white_agent_logs() -> List[AgentLog]:
    """Parse the white agent debug log file."""
    logs = []
    
    if not DEBUG_LOG_PATH.exists():
        return logs
    
    try:
        with open(DEBUG_LOG_PATH, "r") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    logs.append(AgentLog(
                        timestamp=entry.get("timestamp", 0),
                        location=entry.get("location", ""),
                        message=entry.get("message", ""),
                        data=entry.get("data", {}),
                        hypothesis_id=entry.get("hypothesisId", "")
                    ))
                except json.JSONDecodeError:
                    continue
    except Exception:
        pass
    
    return logs


# =============================================================================
# Docker Utilities
# =============================================================================

def get_docker_container_info(task_name: str) -> Tuple[str, str]:
    """Get Docker container and image info for the task."""
    container_name = ""
    image_name = ""
    
    try:
        result = subprocess.run(
            ["docker", "ps", "-a", "--filter", f"name=task-{task_name}",
             "--format", "{{.Names}}|{{.Image}}"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            parts = result.stdout.strip().split("|")
            if len(parts) >= 2:
                container_name = parts[0]
                image_name = parts[1]
    except Exception:
        pass
    
    if not image_name:
        try:
            result = subprocess.run(
                ["docker", "images", "--filter", f"reference=*{task_name}*",
                 "--format", "{{.Repository}}:{{.Tag}}"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0 and result.stdout.strip():
                image_name = result.stdout.strip().split("\n")[0]
        except Exception:
            pass
    
    return container_name, image_name


# =============================================================================
# Report Generation
# =============================================================================

def generate_report(ctx: RunContext) -> str:
    """Generate a markdown report from the run context."""
    report = []
    timestamp = datetime.fromtimestamp(ctx.start_time).strftime("%Y-%m-%d %H:%M:%S")
    score = ctx.checkpoints.get("score", 0)
    max_score = ctx.checkpoints.get("max_score", 5)
    percentage = (score / max_score * 100) if max_score > 0 else 0
    status_emoji = "✅" if score == max_score else "⚠️" if score > 0 else "❌"
    
    # Header
    report.append("# TheAgentCompany Benchmark Report")
    report.append("")
    report.append(f"**Task:** `{ctx.task_name}`  ")
    report.append(f"**Mode:** `{ctx.mode}`  ")
    report.append(f"**Timestamp:** {timestamp}  ")
    report.append(f"**Duration:** {ctx.duration():.1f}s  ")
    report.append(f"**Score:** {status_emoji} **{score}/{max_score}** ({percentage:.0f}%)")
    report.append("")
    
    # Summary
    report.append("---")
    report.append("")
    report.append("## Summary")
    report.append("")
    
    if ctx.task_specific.get("message_content"):
        report.append(f"**Message Sent:** `{ctx.task_specific['message_content']}`")
        report.append("")
    
    # Checkpoint Results Table
    report.append("### Checkpoint Results")
    report.append("")
    report.append("| # | Checkpoint | Status |")
    report.append("|---|------------|--------|")
    
    if ctx.checkpoint_results:
        for cp in ctx.checkpoint_results:
            status = "✅ PASS" if cp.passed else "❌ FAIL"
            report.append(f"| {cp.number} | {cp.description} | {status} |")
    else:
        # Fallback to checkpoints dict
        for key, value in ctx.checkpoints.items():
            if key.startswith("checkpoint_"):
                num = key.split("_")[1]
                status = "✅ PASS" if value else "❌ FAIL"
                report.append(f"| {num} | {key} | {status} |")
    
    report.append("")
    
    # Execution Timeline
    report.append("---")
    report.append("")
    report.append("## Execution Timeline")
    report.append("")
    
    if ctx.execution_steps:
        report.append("```")
        base_time = ctx.start_time
        for step in ctx.execution_steps:
            elapsed = step.timestamp - base_time
            icon = {"success": "✓", "error": "✗", "warning": "!", "info": "→"}.get(step.status, "→")
            line = f"[{elapsed:6.1f}s] {icon} {step.event}"
            if step.details:
                line += f" - {step.details}"
            report.append(line)
        report.append("```")
    else:
        report.append("*No execution steps recorded*")
    
    report.append("")
    
    # System Configuration
    report.append("---")
    report.append("")
    report.append("## System Configuration")
    report.append("")
    report.append("### Agent Endpoints")
    report.append("")
    report.append(f"- **Green Agent:** `{ctx.green_url}`")
    report.append(f"- **White Agent:** `{ctx.white_url}`")
    report.append(f"- **RocketChat:** `{ROCKETCHAT_URL}`")
    report.append(f"- **Plane:** `{PLANE_URL}`")
    report.append(f"- **GitLab:** `{GITLAB_URL}`")
    report.append(f"- **ownCloud:** `{OWNCLOUD_URL}`")
    report.append("")
    
    report.append("### Pre-flight Status")
    report.append("")
    if ctx.preflight_green or ctx.mode == "full":
        report.append(f"- Green Agent: {'✅ OK' if ctx.preflight_green else '❌ Failed'}")
    if ctx.preflight_white or ctx.mode in ["full", "direct"]:
        report.append(f"- White Agent: {'✅ OK' if ctx.preflight_white else '❌ Failed'}")
    report.append(f"- RocketChat: {'✅ OK' if ctx.preflight_rocketchat else '❌ Failed'}")
    if ctx.preflight_plane:
        report.append(f"- Plane: {'✅ OK' if ctx.preflight_plane else '❌ Failed'}")
    if ctx.preflight_gitlab:
        report.append(f"- GitLab: {'✅ OK' if ctx.preflight_gitlab else '❌ Failed'}")
    if ctx.preflight_owncloud:
        report.append(f"- ownCloud: {'✅ OK' if ctx.preflight_owncloud else '❌ Failed'}")
    report.append("")
    
    if ctx.docker_image:
        report.append("### Docker Configuration")
        report.append("")
        report.append(f"- **Image:** `{ctx.docker_image}`")
        if ctx.docker_container:
            report.append(f"- **Container:** `{ctx.docker_container}`")
        report.append("")
    
    # White Agent Logs
    report.append("---")
    report.append("")
    report.append("## White Agent Execution Log")
    report.append("")
    
    if ctx.white_logs:
        report.append("### LLM Planning Steps")
        report.append("")
        
        # Build iteration data
        current_iteration = 0
        iterations_data = {}
        
        for log in ctx.white_logs:
            if log.location == "plan:llm_call_start" and "iteration" in log.data:
                current_iteration = log.data["iteration"]
                if current_iteration not in iterations_data:
                    iterations_data[current_iteration] = {
                        "model": log.data.get("model", "unknown"),
                        "action": None,
                        "reasoning": None,
                        "params": None,
                        "response_len": 0,
                        "error": None
                    }
            elif log.location == "plan:llm_call_success" and current_iteration in iterations_data:
                iterations_data[current_iteration]["response_len"] = log.data.get("response_len", 0)
            elif log.location == "plan:before_parse" and current_iteration:
                snippet = log.data.get("content_snippet", "")
                if snippet:
                    try:
                        parsed = json.loads(snippet)
                        if current_iteration in iterations_data:
                            iterations_data[current_iteration]["action"] = parsed.get("action", {}).get("type", "unknown")
                            iterations_data[current_iteration]["reasoning"] = parsed.get("reasoning", "")
                            iterations_data[current_iteration]["params"] = parsed.get("action", {}).get("parameters", {})
                    except:
                        pass
            elif log.location == "plan:error" and current_iteration in iterations_data:
                iterations_data[current_iteration]["error"] = {
                    "type": log.data.get("error_type", "unknown"),
                    "msg": log.data.get("error_msg", "")
                }
        
        if iterations_data:
            for iter_num in sorted(iterations_data.keys()):
                data = iterations_data[iter_num]
                report.append(f"#### Iteration {iter_num}")
                report.append("")
                report.append("| Property | Value |")
                report.append("|----------|-------|")
                report.append(f"| **Model** | `{data['model']}` |")
                report.append(f"| **Action** | `{data['action'] or 'N/A'}` |")
                
                if data.get("params"):
                    params_str = ", ".join(f"{k}={v}" for k, v in data["params"].items())
                    if len(params_str) > 50:
                        params_str = params_str[:50] + "..."
                    report.append(f"| **Parameters** | `{params_str}` |")
                
                report.append("")
                
                if data.get("reasoning"):
                    reasoning = data["reasoning"]
                    if len(reasoning) > 200:
                        reasoning = reasoning[:200] + "..."
                    report.append(f"> **Reasoning:** {reasoning}")
                    report.append("")
                
                if data.get("error"):
                    report.append(f"⚠️ **Error:** `{data['error']['type']}` - {data['error']['msg'][:100]}")
                    report.append("")
        
        # Task completion info
        for log in ctx.white_logs:
            if log.location == "execute_task:completed":
                report.append("### Task Completion")
                report.append("")
                report.append(f"- **Iterations Used:** {log.data.get('iterations', 'N/A')}")
                report.append(f"- **Result:** {log.data.get('result', 'N/A')}")
                report.append("")
                break
        
        # Raw log
        report.append("### Raw Debug Log")
        report.append("")
        report.append("<details>")
        report.append("<summary>Click to expand full log</summary>")
        report.append("")
        report.append("```json")
        for log in ctx.white_logs:
            log_entry = {
                "timestamp": log.timestamp,
                "location": log.location,
                "message": log.message,
                "data": log.data
            }
            report.append(json.dumps(log_entry))
        report.append("```")
        report.append("")
        report.append("</details>")
        report.append("")
    else:
        report.append("*No white agent logs captured*")
        report.append("")
    
    # Green Agent Response
    report.append("---")
    report.append("")
    report.append("## Green Agent Response")
    report.append("")
    
    if ctx.green_response:
        report.append(f"**Execution Time:** {ctx.green_elapsed:.1f}s")
        report.append("")
        
        if "result" in ctx.green_response:
            result = ctx.green_response["result"]
            parts = result.get("parts", [])
            
            for part in parts:
                if part.get("type") == "text" or part.get("kind") == "text":
                    report.append(f"**Summary:** {part.get('text', 'N/A')}")
                    report.append("")
        
        report.append("<details>")
        report.append("<summary>Click to expand full response</summary>")
        report.append("")
        report.append("```json")
        report.append(json.dumps(ctx.green_response, indent=2))
        report.append("```")
        report.append("")
        report.append("</details>")
        report.append("")
    else:
        report.append("*No green agent response captured*")
        report.append("")
    
    # Errors
    if ctx.errors:
        report.append("---")
        report.append("")
        report.append("## Errors")
        report.append("")
        for error in ctx.errors:
            report.append(f"- ❌ {error}")
        report.append("")
    
    # Footer
    report.append("---")
    report.append("")
    report.append(f"*Report generated at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")
    
    return "\n".join(report)


def save_report(ctx: RunContext, report_path: Optional[Path] = None) -> Path:
    """Save the report to a file."""
    REPORTS_DIR.mkdir(exist_ok=True)
    
    if report_path is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = REPORTS_DIR / f"report_{ctx.task_name}_{timestamp}.md"
    
    report_content = generate_report(ctx)
    
    with open(report_path, "w") as f:
        f.write(report_content)
    
    return report_path


# =============================================================================
# Abstract Base Class for Task Handlers
# =============================================================================

class PMTaskRunner(ABC):
    """
    Abstract base class for all PM task handlers.
    
    Subclasses must implement:
    - TASK_NAME: str - The task identifier (e.g., "pm-send-hello-message")
    - DEPENDENCIES: List[str] - Required services (e.g., ["rocketchat", "plane"])
    - CHECKPOINTS: List[Tuple[str, str]] - List of (key, description) tuples
    - verify_checkpoints() - Method to verify task completion
    """
    
    # Class attributes to override in subclasses
    TASK_NAME: str = ""
    DEPENDENCIES: List[str] = []
    CHECKPOINTS: List[Tuple[str, str]] = []
    
    def __init__(self, ctx: Optional[RunContext] = None):
        """Initialize the task runner with an optional context."""
        self.ctx = ctx or RunContext(task_name=self.TASK_NAME)
        self.ctx.task_name = self.TASK_NAME
    
    @abstractmethod
    def verify_checkpoints(self) -> Dict[str, Any]:
        """
        Verify task-specific checkpoints.
        
        Returns:
            Dict containing checkpoint results with keys:
            - checkpoint_1, checkpoint_2, etc.: bool
            - score: int
            - max_score: int
            - Any task-specific data
        """
        pass
    
    def get_task_instruction(self) -> str:
        """Read task.md from TheAgentCompany tasks directory."""
        task_path = TASKS_BASE_PATH / self.TASK_NAME / "task.md"
        if not task_path.exists():
            raise FileNotFoundError(f"Task specification not found: {task_path}")
        
        with open(task_path, "r") as f:
            return f.read().strip()
    
    def check_dependencies(self) -> Dict[str, bool]:
        """Check if all required services are available."""
        checks = {}
        
        if "rocketchat" in self.DEPENDENCIES:
            checks["rocketchat"] = check_rocketchat()
        if "plane" in self.DEPENDENCIES:
            checks["plane"] = check_plane()
        if "gitlab" in self.DEPENDENCIES:
            checks["gitlab"] = check_gitlab()
        if "owncloud" in self.DEPENDENCIES:
            checks["owncloud"] = check_owncloud()
        
        return checks
    
    def run_preflight(self, mode: str = "full") -> bool:
        """Run pre-flight checks for all required services."""
        print("\n[1] Pre-flight checks...")
        print()
        
        all_ok = True
        green_url, white_url = get_agent_urls()
        self.ctx.green_url = green_url
        self.ctx.white_url = white_url
        
        # Check agents
        if mode == "full":
            green_ok = check_agent("Green", green_url)
            self.ctx.preflight_green = green_ok
            if green_ok:
                print(f"    Green agent: OK ({green_url})")
            else:
                print(f"    Green agent: FAILED ({green_url})")
                all_ok = False
        
        if mode in ["full", "direct"]:
            white_ok = check_agent("White", white_url)
            self.ctx.preflight_white = white_ok
            if white_ok:
                print(f"    White agent: OK ({white_url})")
            else:
                print(f"    White agent: FAILED ({white_url})")
                all_ok = False
        
        # Check dependencies
        dep_checks = self.check_dependencies()
        
        if "rocketchat" in dep_checks:
            self.ctx.preflight_rocketchat = dep_checks["rocketchat"]
            status = "OK" if dep_checks["rocketchat"] else "FAILED"
            print(f"    RocketChat:  {status} ({ROCKETCHAT_URL})")
            if not dep_checks["rocketchat"]:
                all_ok = False
        
        if "plane" in dep_checks:
            self.ctx.preflight_plane = dep_checks["plane"]
            status = "OK" if dep_checks["plane"] else "FAILED"
            print(f"    Plane:       {status} ({PLANE_URL})")
            if not dep_checks["plane"]:
                all_ok = False
        
        if "gitlab" in dep_checks:
            self.ctx.preflight_gitlab = dep_checks["gitlab"]
            status = "OK" if dep_checks["gitlab"] else "FAILED"
            print(f"    GitLab:      {status} ({GITLAB_URL})")
            if not dep_checks["gitlab"]:
                all_ok = False
        
        if "owncloud" in dep_checks:
            self.ctx.preflight_owncloud = dep_checks["owncloud"]
            status = "OK" if dep_checks["owncloud"] else "FAILED"
            print(f"    ownCloud:    {status} ({OWNCLOUD_URL})")
            if not dep_checks["owncloud"]:
                all_ok = False
        
        print()
        return all_ok
    
    def run_full_mode(self) -> bool:
        """Run full integration test via Green agent."""
        print(f"\n[2] Sending task to Green agent...")
        print(f"    Task: {self.TASK_NAME}")
        print()
        
        self.ctx.add_step("Task submission", f"Sending {self.TASK_NAME} to Green agent")
        
        green_url, white_url = get_agent_urls()
        
        task_params = {
            "white_url": white_url,
            "task_name": self.TASK_NAME
        }
        
        a2a_request = {
            "jsonrpc": "2.0",
            "method": "message/send",
            "params": {
                "message": {
                    "message_id": str(uuid.uuid4()),
                    "role": "user",
                    "parts": [
                        {
                            "type": "text",
                            "text": json.dumps(task_params)
                        }
                    ]
                }
            },
            "id": f"pm-task-{self.TASK_NAME}-{int(time.time())}"
        }
        
        print("[3] Execution progress...")
        print("    - Sending request to Green agent...")
        print("    - This may take several minutes (Docker + LLM operations)")
        print()
        
        self.ctx.add_step("Green agent request", "Waiting for Docker + LLM operations")
        
        FULL_MODE_TIMEOUT = 600
        
        try:
            start_time = time.time()
            response = requests.post(
                green_url,
                json=a2a_request,
                headers={"Content-Type": "application/json"},
                timeout=FULL_MODE_TIMEOUT
            )
            elapsed = time.time() - start_time
            
            if response.status_code == 200:
                result = response.json()
                print(f"    - Green agent completed in {elapsed:.1f}s")
                print()
                
                self.ctx.green_response = result
                self.ctx.green_elapsed = elapsed
                self.ctx.add_step("Green agent completed", f"Took {elapsed:.1f}s", "success")
                
                if "result" in result:
                    agent_result = result.get("result", {})
                    parts = agent_result.get("parts", [])
                    
                    for part in parts:
                        if part.get("kind") == "text" or part.get("type") == "text":
                            text = part.get("text", "")
                            print(f"    Result: {text}")
                            break
                
                return True
            else:
                error_msg = f"HTTP {response.status_code}: {response.text[:200]}"
                print(f"    - Request failed: HTTP {response.status_code}")
                print(f"    - Response: {response.text[:500]}")
                self.ctx.errors.append(error_msg)
                self.ctx.add_step("Green agent failed", error_msg, "error")
                return False
        
        except requests.exceptions.Timeout:
            elapsed = time.time() - start_time
            print(f"    - Request timed out after {elapsed:.0f}s")
            self.ctx.errors.append(f"Timeout after {elapsed:.0f}s")
            self.ctx.add_step("Request timeout", f"After {elapsed:.0f}s", "error")
            return False
        
        except requests.exceptions.ConnectionError as e:
            print(f"    - Connection error: Could not reach Green agent")
            self.ctx.errors.append(f"Connection error: {str(e)[:100]}")
            self.ctx.add_step("Connection error", str(e)[:100], "error")
            return False
        
        except Exception as e:
            print(f"    - Unexpected error: {type(e).__name__}")
            print(f"    - Details: {str(e)[:300]}")
            self.ctx.errors.append(f"{type(e).__name__}: {str(e)[:100]}")
            self.ctx.add_step("Unexpected error", str(e)[:100], "error")
            return False
    
    def run_direct_mode(self) -> bool:
        """Run task directly via White agent (bypass Green)."""
        print(f"\n[2] Sending task directly to White agent...")
        print(f"    Task: {self.TASK_NAME}")
        print()
        
        _, white_url = get_agent_urls()
        task_instruction = self.get_task_instruction()
        
        a2a_request = {
            "jsonrpc": "2.0",
            "method": "message/send",
            "params": {
                "message": {
                    "message_id": str(uuid.uuid4()),
                    "role": "user",
                    "parts": [
                        {
                            "type": "text",
                            "text": task_instruction
                        }
                    ]
                }
            },
            "id": f"pm-task-direct-{int(time.time())}"
        }
        
        print("[3] Execution progress...")
        print("    - Sending task instruction to White agent...")
        
        try:
            response = requests.post(
                white_url,
                json=a2a_request,
                headers={"Content-Type": "application/json"},
                timeout=180
            )
            
            if response.status_code == 200:
                result = response.json()
                print("    - White agent received task")
                print("    - Executing task...")
                print()
                
                result_str = json.dumps(result, indent=2)
                if len(result_str) > 800:
                    print(f"    {result_str[:800]}...")
                else:
                    print(f"    {result_str}")
                
                return True
            else:
                print(f"    - Request failed: HTTP {response.status_code}")
                return False
        
        except requests.exceptions.Timeout:
            print("    - Request timed out")
            return False
        
        except Exception as e:
            print(f"    - Error: {e}")
            return False
    
    def run_verify_mode(self) -> bool:
        """Verification only mode - just check service state."""
        print(f"\n[2] Skipping task execution (verify mode)")
        print()
        print("[3] Checking service state...")
        return True
    
    def print_verification_results(self, results: Dict[str, Any]):
        """Print verification results in a formatted way."""
        print("\n[4] Verification results:")
        print()
        
        for i, (key, description) in enumerate(self.CHECKPOINTS, 1):
            passed = results.get(key, False)
            status = "PASS" if passed else "FAIL"
            print(f"    Checkpoint {i} ({description}): {status}")
            
            # Add to checkpoint results for report
            self.ctx.checkpoint_results.append(CheckpointResult(
                number=i,
                description=description,
                passed=passed
            ))
        
        print()
        score = results.get("score", 0)
        max_score = results.get("max_score", len(self.CHECKPOINTS))
        percentage = (score / max_score * 100) if max_score > 0 else 0
        print(f"    Score: {score}/{max_score} ({percentage:.0f}%)")
        
        # Store in context
        self.ctx.checkpoints = results
    
    def run(self, mode: str = "full", generate_report: bool = False) -> RunContext:
        """
        Execute the task with the specified mode.
        
        Args:
            mode: One of "full", "direct", "verify"
            generate_report: Whether to save a markdown report
        
        Returns:
            RunContext with all execution data
        """
        self.ctx.mode = mode
        self.ctx.start_time = time.time()
        self.ctx.add_step("Initialization", f"Mode: {mode}")
        
        # Clear debug log for fresh capture
        if mode in ["full", "direct"]:
            clear_debug_log()
        
        # Header
        print("=" * 50)
        print(f"{self.TASK_NAME} Task Runner")
        print(f"Mode: {mode}")
        print("=" * 50)
        
        # Preflight
        self.ctx.add_step("Pre-flight checks", "Checking connectivity")
        if not self.run_preflight(mode):
            print("\nPre-flight checks failed.")
            if mode != "verify":
                self.ctx.end_time = time.time()
                return self.ctx
        
        # Get Docker info
        if mode == "full":
            _, docker_image = get_docker_container_info(self.TASK_NAME)
            self.ctx.docker_image = docker_image
        
        # Execute
        success = False
        if mode == "full":
            success = self.run_full_mode()
        elif mode == "direct":
            success = self.run_direct_mode()
        elif mode == "verify":
            success = self.run_verify_mode()
        
        # Capture white agent logs
        self.ctx.white_logs = parse_white_agent_logs()
        if self.ctx.white_logs:
            self.ctx.add_step("White agent logs captured", f"{len(self.ctx.white_logs)} entries", "success")
        
        # Verify checkpoints
        self.ctx.add_step("Verification", "Checking task completion")
        results = self.verify_checkpoints()
        self.print_verification_results(results)
        
        status = "success" if results.get("score", 0) == results.get("max_score", len(self.CHECKPOINTS)) else "warning"
        self.ctx.add_step("Verification complete", f"Score: {results.get('score', 0)}/{results.get('max_score', len(self.CHECKPOINTS))}", status)
        
        self.ctx.end_time = time.time()
        
        # Footer
        print()
        print("=" * 50)
        if success:
            print("Task execution complete. Check results above.")
        else:
            print("Task encountered issues. Check logs for details.")
        print("=" * 50)
        
        # Generate report if requested
        if generate_report:
            report_path = save_report(self.ctx)
            print()
            print(f"📄 Report saved to: {report_path}")
        
        return self.ctx
