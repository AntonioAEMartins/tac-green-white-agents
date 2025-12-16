import os
import json
import uuid
import logging
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import dotenv
import uvicorn
import httpx
import docker
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.apps import A2AStarletteApplication
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCard, AgentCapabilities, AgentSkill, Task, TaskStatus, Message, TextPart, DataPart
from a2a.utils import new_agent_text_message

dotenv.load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Define the 10 selected TheAgentCompany tasks
SELECTED_TASKS = [
    # LLM-based evaluators
    {
        "name": "sde-find-api",
        "evaluator_type": "llm",
        "dependencies": ["plane"],
    },
    {
        "name": "sde-add-wiki-page",
        "evaluator_type": "llm",
        "dependencies": ["gitlab"],
    },
    {
        "name": "sde-create-new-repo",
        "evaluator_type": "llm",
        "dependencies": ["rocketchat", "gitlab"],
    },
    {
        "name": "hr-resume-screening",
        "evaluator_type": "llm",
        "dependencies": ["rocketchat", "owncloud"],
    },
    {
        "name": "hr-collect-feedbacks",
        "evaluator_type": "llm",
        "dependencies": ["rocketchat"],
    },
    # Deterministic evaluators
    {
        "name": "hr-get-valid-password",
        "evaluator_type": "deterministic",
        "dependencies": ["rocketchat"],
    },
    {
        "name": "sde-close-an-issue",
        "evaluator_type": "deterministic",
        "dependencies": ["gitlab"],
    },
    {
        "name": "pm-send-hello-message",
        "evaluator_type": "deterministic",
        "dependencies": ["rocketchat"],
    },
    {
        "name": "pm-create-plane-issue",
        "evaluator_type": "deterministic",
        "dependencies": ["plane"],
    },
    {
        "name": "pm-create-channel-message",
        "evaluator_type": "deterministic",
        "dependencies": ["rocketchat"],
    },
    # Additional PM tasks for debugging (NO NPC required)
    {
        "name": "pm-add-new-moderator",
        "evaluator_type": "deterministic",
        "dependencies": ["rocketchat"],
    },
    {
        "name": "pm-create-channel-message-medium",
        "evaluator_type": "deterministic",
        "dependencies": ["rocketchat"],
    },
    {
        "name": "pm-change-channel-ownership",
        "evaluator_type": "deterministic",
        "dependencies": ["rocketchat"],
    },
    {
        "name": "pm-create-channel-new-leader",
        "evaluator_type": "deterministic",
        "dependencies": ["rocketchat"],
    },
    # EXCLUDED - Require NPC system which is not working:
    # - pm-send-notification-to-corresponding-user
    # - pm-schedule-meeting-1
    # - pm-schedule-meeting-2
]

TASKS_BASE_PATH = Path(__file__).parent.parent / "docs" / "tasks"


def prepare_green_card(url: str, public_url: str | None = None) -> AgentCard:
    skill = AgentSkill(
        id="theagentcompany_eval",
        name="TheAgentCompany Evaluation",
        description="Evaluates agents on TheAgentCompany benchmark tasks.",
        tags=["eval", "benchmark", "theagentcompany"],
        examples=[],
    )
    effective_url = public_url or url
    return AgentCard(
        name="theagentcompany-green",
        description="Green agent orchestrator for TheAgentCompany benchmark.",
        url=effective_url,
        version="1.0.0",
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        capabilities=AgentCapabilities(),
        skills=[skill],
    )


async def call_white(white_url: str, text: str, context_id: str | None, timeout: int = 600) -> Message:
    """Call white agent via A2A protocol."""
    payload = {
        "jsonrpc": "2.0",
        "method": "message/send",
        "params": {
            "message": {
                "message_id": str(uuid.uuid4()),
                "role": "user",
                "parts": [{"type": "text", "text": text}],
            }
        },
        "id": str(uuid.uuid4()),
    }
    if context_id:
        payload["context_id"] = context_id
    if "/to_agent/" in white_url:
        target = white_url.rstrip("/")
    else:
        target = white_url.rstrip("/") + "/a2a"

    logger.info(f"Calling white agent at {target}")
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(target, json=payload)
        resp.raise_for_status()
        data = resp.json()
        result = data.get("result")
        if not result:
            raise RuntimeError("No result from white agent")
        return Message.model_validate(result)


def read_task_specification(task_name: str) -> str:
    """Read task.md file from task directory."""
    task_path = TASKS_BASE_PATH / task_name / "task.md"
    if not task_path.exists():
        raise FileNotFoundError(f"Task specification not found: {task_path}")

    with open(task_path, "r") as f:
        content = f.read()

    logger.info(f"Read task specification for {task_name}: {len(content)} characters")
    return content


def get_task_image(task_name: str) -> str:
    """Get Docker image for a task - use pre-pulled if available, otherwise build locally."""
    # Pre-pulled image naming convention from TheAgentCompany
    prepulled_image = f"ghcr.io/theagentcompany/{task_name}-image:1.0.0"
    
    # Check if pre-pulled image exists
    client = docker.from_env()
    try:
        client.images.get(prepulled_image)
        logger.info(f"Using pre-pulled image: {prepulled_image}")
        return prepulled_image
    except docker.errors.ImageNotFound:
        # Fall back to building locally
        logger.info(f"Pre-pulled image not found, building locally for: {task_name}")
        return build_task_image_local(task_name)


def build_task_image_local(task_name: str) -> str:
    """Build Docker image for a task locally (fallback when pre-pulled not available)."""
    task_dir = TASKS_BASE_PATH / task_name
    image_name = f"theagentcompany/{task_name}:local"

    logger.info(f"Building Docker image for task: {task_name}")

    try:
        # Use docker build command
        result = subprocess.run(
            ["docker", "build", "-t", image_name, str(task_dir)],
            capture_output=True,
            text=True,
            check=True
        )
        logger.info(f"Successfully built image: {image_name}")
        return image_name
    except subprocess.CalledProcessError as e:
        logger.error(f"Failed to build image for {task_name}: {e.stderr}")
        raise


def run_task_container(task_name: str, image_name: str) -> str:
    """Run task container and return container ID."""
    client = docker.from_env()

    logger.info(f"Running container for task: {task_name}")

    # Determine network mode based on platform
    # host mode works on Linux, but on macOS/Windows Docker Desktop we need bridge mode
    import platform
    system = platform.system().lower()
    
    # Get TheAgentCompany service host - default to hostname, allow override
    tac_host = os.environ.get("TAC_HOST", "the-agent-company.com")
    
    # Container configuration
    container_config = {
        "image": image_name,
        "command": "sleep infinity",
        "detach": True,
        "name": f"task-{task_name}-{uuid.uuid4().hex[:8]}",
        "auto_remove": False,  # Keep container for evaluation
    }
    
    if system == "linux":
        # Linux: use host network for direct access
        container_config["network_mode"] = "host"
    else:
        # macOS/Windows: use bridge network with environment variables
        # Pass service URLs as environment variables for the container
        container_config["environment"] = {
            "TAC_HOST": tac_host,
            "ROCKETCHAT_URL": f"http://{tac_host}:3000",
            "GITLAB_URL": f"http://{tac_host}:8929",
            "PLANE_URL": f"http://{tac_host}:8091",
            "OWNCLOUD_URL": f"http://{tac_host}:8092",
        }
        # For Docker Desktop, host.docker.internal can access host services
        container_config["extra_hosts"] = {
            "the-agent-company.com": "host-gateway",
            "host.docker.internal": "host-gateway",
        }
    
    container = client.containers.run(**container_config)

    logger.info(f"Started container: {container.id} (network: {'host' if system == 'linux' else 'bridge with host-gateway'})")
    return container.id


def execute_in_container(container_id: str, command: str) -> tuple[int, str]:
    """Execute a command in a running container."""
    client = docker.from_env()
    container = client.containers.get(container_id)

    logger.info(f"Executing command in container {container_id}: {command}")

    exit_code, output = container.exec_run(command, workdir="/workspace")
    output_str = output.decode("utf-8") if output else ""

    logger.info(f"Command exit code: {exit_code}")
    return exit_code, output_str


def run_evaluation(container_id: str, task_name: str) -> Dict[str, Any]:
    """Run evaluation inside task container."""
    logger.info(f"Running evaluation for task: {task_name}")

    # Execute the evaluator
    exit_code, output = execute_in_container(
        container_id,
        "python /utils/eval.py"
    )

    # Parse evaluation output
    try:
        # The evaluator typically outputs JSON with scores and checkpoint results
        # We'll capture the output and parse it
        result = {
            "task_name": task_name,
            "exit_code": exit_code,
            "output": output,
            "success": exit_code == 0,
        }

        # Try to extract score information from output
        # TheAgentCompany evaluators typically print results
        if "score" in output.lower() or "checkpoint" in output.lower():
            result["evaluation_output"] = output

        logger.info(f"Evaluation completed with exit code {exit_code}")
        return result

    except Exception as e:
        logger.error(f"Error parsing evaluation output: {e}")
        return {
            "task_name": task_name,
            "exit_code": exit_code,
            "output": output,
            "success": False,
            "error": str(e),
        }


def cleanup_container(container_id: str):
    """Stop and remove container."""
    try:
        client = docker.from_env()
        container = client.containers.get(container_id)
        container.stop()
        container.remove()
        logger.info(f"Cleaned up container: {container_id}")
    except Exception as e:
        logger.warning(f"Error cleaning up container {container_id}: {e}")


def parse_request(user_input: str) -> Dict[str, str]:
    """Parse user input to extract white agent URL and task selection."""
    try:
        obj = json.loads(user_input)
    except Exception:
        obj = {}

    return {
        "white_url": obj.get("white_url", os.getenv("WHITE_AGENT_URL", "")),
        "task_name": obj.get("task_name", ""),  # Optional: specific task to run
        "run_all": obj.get("run_all", False),  # Run all 10 tasks
    }


class GreenExecutor(AgentExecutor):
    def __init__(self):
        pass

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        params = parse_request(context.get_user_input())
        white_url = params["white_url"]

        if not white_url:
            await event_queue.enqueue_event(
                new_agent_text_message("Missing white_url. Please provide white agent URL.")
            )
            return

        # Determine which tasks to run
        tasks_to_run = []
        if params["task_name"]:
            # Run specific task
            task_config = next(
                (t for t in SELECTED_TASKS if t["name"] == params["task_name"]),
                None
            )
            if task_config:
                tasks_to_run = [task_config]
            else:
                await event_queue.enqueue_event(
                    new_agent_text_message(f"Task not found: {params['task_name']}")
                )
                return
        elif params["run_all"]:
            # Run all 10 tasks
            tasks_to_run = SELECTED_TASKS
        else:
            # Default: run first task as demo
            tasks_to_run = [SELECTED_TASKS[0]]

        await event_queue.enqueue_event(
            new_agent_text_message(f"Running {len(tasks_to_run)} task(s)...")
        )

        results = []
        ctx_id = None

        for task_config in tasks_to_run:
            task_name = task_config["name"]
            container_id = None

            try:
                await event_queue.enqueue_event(
                    new_agent_text_message(f"Starting task: {task_name}")
                )

                # Read task specification
                task_spec = read_task_specification(task_name)

                # Get task image (use pre-pulled if available, otherwise build)
                image_name = get_task_image(task_name)
                container_id = run_task_container(task_name, image_name)

                # Initialize task environment (if init.sh exists)
                execute_in_container(container_id, "bash /utils/init.sh || true")

                # Send task to white agent
                await event_queue.enqueue_event(
                    new_agent_text_message(f"Sending task to white agent: {task_name}")
                )

                msg = await call_white(white_url, task_spec, ctx_id)
                ctx_id = msg.context_id or ctx_id

                # White agent has completed the task
                await event_queue.enqueue_event(
                    new_agent_text_message(f"White agent completed task: {task_name}")
                )

                # Run evaluation
                eval_result = run_evaluation(container_id, task_name)
                eval_result["evaluator_type"] = task_config["evaluator_type"]
                results.append(eval_result)

                await event_queue.enqueue_event(
                    new_agent_text_message(
                        f"Task {task_name}: {'PASSED' if eval_result['success'] else 'FAILED'}"
                    )
                )

            except Exception as e:
                logger.error(f"Error running task {task_name}: {e}")
                results.append({
                    "task_name": task_name,
                    "success": False,
                    "error": str(e),
                })
                await event_queue.enqueue_event(
                    new_agent_text_message(f"Task {task_name}: ERROR - {str(e)}")
                )

            finally:
                # Cleanup container
                if container_id:
                    cleanup_container(container_id)

        # Compile summary
        total_tasks = len(results)
        passed_tasks = sum(1 for r in results if r.get("success", False))
        success_rate = (passed_tasks / total_tasks * 100) if total_tasks > 0 else 0

        summary = f"Evaluation complete: {passed_tasks}/{total_tasks} tasks passed ({success_rate:.1f}%)"

        # Create task result
        task_id = uuid.uuid4().hex
        context_id = ctx_id or uuid.uuid4().hex

        task = Task(
            id=task_id,
            context_id=context_id,
            status=TaskStatus(state="completed"),
            metadata={
                "total_tasks": total_tasks,
                "passed_tasks": passed_tasks,
                "success_rate": success_rate,
                "results": results,
            },
        )

        parts = [
            TextPart(text=summary),
            DataPart(data={
                "total_tasks": total_tasks,
                "passed_tasks": passed_tasks,
                "success_rate": success_rate,
                "results": results,
            })
        ]

        message = Message(
            message_id=uuid.uuid4().hex,
            task_id=task_id,
            context_id=context_id,
            role="agent",
            parts=parts,
        )

        await event_queue.enqueue_event(new_agent_text_message(summary, context_id=context_id))
        await event_queue.enqueue_event({"root": message})

        return

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        return None


def build_app(host: str, port: int) -> A2AStarletteApplication:
    url = f"http://{host}:{port}"
    public_url = os.getenv("PUBLIC_AGENT_URL") or os.getenv("PUBLIC_URL")
    card = prepare_green_card(url, public_url)
    handler = DefaultRequestHandler(
        agent_executor=GreenExecutor(),
        task_store=InMemoryTaskStore(),
    )
    return A2AStarletteApplication(
        agent_card=card,
        http_handler=handler,
    )


def main():
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("AGENT_PORT", "7100"))
    app = build_app(host, port)
    uvicorn.run(app.build(), host=host, port=port)


if __name__ == "__main__":
    main()
