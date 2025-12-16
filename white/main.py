import os
import re
import json
import logging
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field

import dotenv
import uvicorn
import httpx
from openai import OpenAI
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.apps import A2AStarletteApplication
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentSkill, AgentCard, AgentCapabilities
from a2a.utils import new_agent_text_message

dotenv.load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# #region agent log - debug logging
import socket
DEBUG_LOG_PATH = "/home/ubuntu/.cursor/debug.log"
def _debug_log(hyp, loc, msg, data=None):
    import time; entry = {"hypothesisId": hyp, "location": loc, "message": msg, "data": data or {}, "timestamp": int(time.time()*1000), "sessionId": "white-debug"}
    with open(DEBUG_LOG_PATH, "a") as f: f.write(json.dumps(entry) + "\n")
# #endregion

# #region emoji conversion - convert unicode emojis to text shortcodes for RocketChat
EMOJI_MAP = {
    "\U0001F618": ":kissing_smiling_eyes:",  # 😘
    "\U0001F60D": ":heart_eyes:",  # 😍
    "\U0001F44B": ":wave:",  # 👋
    "\U0001F44D": ":thumbsup:",  # 👍
    "\U0001F44E": ":thumbsdown:",  # 👎
    "\U0001F389": ":tada:",  # 🎉
    "\U0001F525": ":fire:",  # 🔥
    "\U0001F4AF": ":100:",  # 💯
    "\U0001F642": ":slightly_smiling_face:",  # 🙂
    "\U0001F600": ":grinning:",  # 😀
    "\U0001F601": ":grin:",  # 😁
    "\U0001F602": ":joy:",  # 😂
    "\U0001F603": ":smiley:",  # 😃
    "\U0001F604": ":smile:",  # 😄
    "\U0001F605": ":sweat_smile:",  # 😅
    "\U0001F606": ":laughing:",  # 😆
    "\U0001F609": ":wink:",  # 😉
    "\U0001F60A": ":blush:",  # 😊
    "\U0001F60E": ":sunglasses:",  # 😎
    "\U0001F914": ":thinking:",  # 🤔
    "\U0001F917": ":hugs:",  # 🤗
    "\U0001F64F": ":pray:",  # 🙏
    "\u2764\ufe0f": ":heart:",  # ❤️
    "\u2764": ":heart:",  # ❤
    "\U0001F499": ":blue_heart:",  # 💙
    "\U0001F49A": ":green_heart:",  # 💚
    "\U0001F49B": ":yellow_heart:",  # 💛
    "\U0001F49C": ":purple_heart:",  # 💜
    "\U0001F4A1": ":bulb:",  # 💡
    "\u2705": ":white_check_mark:",  # ✅
    "\u274C": ":x:",  # ❌
    "\u26A0\ufe0f": ":warning:",  # ⚠️
    "\U0001F680": ":rocket:",  # 🚀
    "\U0001F4E7": ":email:",  # 📧
    "\U0001F4DD": ":memo:",  # 📝
}

def convert_unicode_emoji_to_shortcode(message: str) -> str:
    """Convert unicode emojis to RocketChat text shortcodes.
    
    RocketChat requires emoji shortcodes like :kissing_smiling_eyes: instead of 
    unicode characters like 😘 for proper evaluation matching.
    """
    if not message:
        return message
    for unicode_char, shortcode in EMOJI_MAP.items():
        message = message.replace(unicode_char, shortcode)
    return message
# #endregion

# #region robust JSON parsing
def extract_json_from_llm_response(content: str) -> Dict[str, Any]:
    """Extract and parse JSON from LLM response with robust error handling.
    
    Handles common LLM mistakes:
    - JSON wrapped in markdown code blocks
    - JavaScript-style comments
    - Trailing commas
    - Control characters
    - Missing quotes around keys (basic cases)
    """
    if not content:
        raise ValueError("Empty content")
    
    original_content = content
    
    # Step 1: Extract from markdown code blocks
    if "```json" in content:
        try:
            content = content.split("```json")[1].split("```")[0].strip()
        except IndexError:
            pass
    elif "```" in content:
        try:
            content = content.split("```")[1].split("```")[0].strip()
        except IndexError:
            pass
    
    # Step 2: Try parsing as-is first (fast path)
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass
    
    # Step 3: Clean content with regex fixes
    import re as _re
    
    # Remove JavaScript-style single-line comments (// ...)
    # Be careful not to remove URLs (http://)
    content = _re.sub(r'(?<!:)//[^\n]*', '', content)
    
    # Remove JavaScript-style multi-line comments (/* ... */)
    content = _re.sub(r'/\*.*?\*/', '', content, flags=_re.DOTALL)
    
    # Remove control characters (except newlines and tabs)
    content = _re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', content)
    
    # Fix trailing commas in arrays/objects
    content = _re.sub(r',(\s*[}\]])', r'\1', content)
    
    # Try parsing after cleaning
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass
    
    # Step 4: Try to find JSON object in the content
    # Look for outermost { } pair
    brace_start = content.find('{')
    if brace_start != -1:
        # Find matching closing brace
        depth = 0
        in_string = False
        escape_next = False
        for i, char in enumerate(content[brace_start:], brace_start):
            if escape_next:
                escape_next = False
                continue
            if char == '\\':
                escape_next = True
                continue
            if char == '"' and not escape_next:
                in_string = not in_string
            elif not in_string:
                if char == '{':
                    depth += 1
                elif char == '}':
                    depth -= 1
                    if depth == 0:
                        json_str = content[brace_start:i+1]
                        # Clean again and try to parse
                        json_str = _re.sub(r'(?<!:)//[^\n]*', '', json_str)
                        json_str = _re.sub(r',(\s*[}\]])', r'\1', json_str)
                        try:
                            return json.loads(json_str)
                        except json.JSONDecodeError:
                            break
    
    # Step 5: If all else fails, raise with helpful error
    raise json.JSONDecodeError(
        f"Could not extract valid JSON from LLM response",
        original_content[:200],
        0
    )
# #endregion

# Service credentials - with environment variable overrides for network flexibility
# Default hostname: the-agent-company.com (Docker setup)
# Override with localhost if running outside Docker or with different network config
DEFAULT_HOST = os.environ.get("TAC_HOST", "the-agent-company.com")

GITLAB_URL = os.environ.get("GITLAB_URL", f"http://{DEFAULT_HOST}:8929")
GITLAB_USER = os.environ.get("GITLAB_USER", "root@local")
GITLAB_PASSWORD = os.environ.get("GITLAB_PASSWORD", "theagentcompany")
# GitLab API token for API operations (session auth doesn't work for /api/v4/)
GITLAB_TOKEN = os.environ.get("GITLAB_TOKEN", "your-gitlab-token-here")

OWNCLOUD_URL = os.environ.get("OWNCLOUD_URL", f"http://{DEFAULT_HOST}:8092")
OWNCLOUD_USER = os.environ.get("OWNCLOUD_USER", "theagentcompany")
OWNCLOUD_PASSWORD = os.environ.get("OWNCLOUD_PASSWORD", "theagentcompany")

PLANE_URL = os.environ.get("PLANE_URL", f"http://{DEFAULT_HOST}:8091")
PLANE_EMAIL = os.environ.get("PLANE_EMAIL", "agent@company.com")
PLANE_PASSWORD = os.environ.get("PLANE_PASSWORD", "theagentcompany")
PLANE_API_KEY = os.environ.get("PLANE_API_KEY", "plane_api_83f868352c6f490aba59b869ffdae1cf")

ROCKETCHAT_URL = os.environ.get("ROCKETCHAT_URL", f"http://{DEFAULT_HOST}:3000")
ROCKETCHAT_USER = os.environ.get("ROCKETCHAT_USER", "theagentcompany")
ROCKETCHAT_PASSWORD = os.environ.get("ROCKETCHAT_PASSWORD", "theagentcompany")

# Agent configuration
MAX_ITERATIONS = int(os.environ.get("MAX_ITERATIONS", "25"))
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-5.2")


@dataclass
class AgentState:
    """Tracks agent execution state."""
    task_instruction: str = ""
    steps_taken: List[Dict[str, Any]] = field(default_factory=list)
    current_plan: List[str] = field(default_factory=list)
    completed: bool = False
    result: str = ""
    workspace_files: Dict[str, str] = field(default_factory=dict)


class ServiceClient:
    """Base class for service clients."""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.session = httpx.Client(timeout=30.0, follow_redirects=True)
        self._authenticated = False

    def close(self):
        self.session.close()


class GitLabClient(ServiceClient):
    """GitLab API client."""

    def __init__(self):
        super().__init__(GITLAB_URL)
        self.token: Optional[str] = GITLAB_TOKEN  # Use API token for /api/v4/ endpoints

    def _get_api_headers(self) -> Dict[str, str]:
        """Get headers for GitLab API calls."""
        return {
            "PRIVATE-TOKEN": self.token,
            "Content-Type": "application/json",
        }

    def _project_api_url(self, project_path: str, suffix: str = "") -> str:
        encoded = project_path.replace("/", "%2F")
        return f"{self.base_url}/api/v4/projects/{encoded}{suffix}"

    def authenticate(self) -> bool:
        """Authenticate with GitLab and obtain access token."""
        try:
            # Get CSRF token from sign-in page
            resp = self.session.get(f"{self.base_url}/users/sign_in")
            csrf_match = re.search(r'name="authenticity_token" value="([^"]+)"', resp.text)
            if not csrf_match:
                logger.error("Could not find CSRF token")
                return False

            csrf_token = csrf_match.group(1)

            # Sign in
            login_data = {
                "authenticity_token": csrf_token,
                "user[login]": GITLAB_USER,
                "user[password]": GITLAB_PASSWORD,
                "user[remember_me]": "0",
            }
            resp = self.session.post(f"{self.base_url}/users/sign_in", data=login_data, follow_redirects=True)

            # GitLab often redirects (302) on success; check session cookie presence as well
            if resp.status_code in [200, 201, 302] and "_gitlab_session" in self.session.cookies:
                self._authenticated = True
                logger.info("GitLab authentication successful")
                return True

            logger.error(f"GitLab authentication failed: {resp.status_code}")
            return False
        except Exception as e:
            logger.error(f"GitLab authentication error: {e}")
            return False

    def close_issue(self, project: str, issue_id: int, comment: Optional[str] = None) -> bool:
        """Close a GitLab issue with optional comment."""
        if not self._authenticated:
            self.authenticate()

        try:
            # Add comment if provided
            if comment:
                # Get issue page to extract CSRF token
                issue_url = f"{self.base_url}/{project}/-/issues/{issue_id}"
                resp = self.session.get(issue_url)
                csrf_match = re.search(r'name="csrf-token" content="([^"]+)"', resp.text)

                if csrf_match:
                    csrf_token = csrf_match.group(1)

                    # Post comment
                    comment_data = {
                        "utf8": "✓",
                        "note[note]": comment,
                        "note[noteable_type]": "Issue",
                        "note[noteable_id]": str(issue_id),
                    }
                    headers = {"X-CSRF-Token": csrf_token}
                    resp = self.session.post(
                        f"{self.base_url}/{project}/-/issues/{issue_id}/notes",
                        data=comment_data,
                        headers=headers
                    )
                    logger.info(f"Added comment to issue {issue_id}: {resp.status_code}")

            # Close issue using API with token authentication
            api_url = f"{self.base_url}/api/v4/projects/{project.replace('/', '%2F')}/issues/{issue_id}"
            resp = self.session.put(api_url, headers=self._get_api_headers(), json={"state_event": "close"})

            if resp.status_code in [200, 201]:
                logger.info(f"Successfully closed issue {issue_id}")
                return True

            logger.error(f"Failed to close issue: {resp.status_code} - {resp.text[:200]}")
            return False
        except Exception as e:
            logger.error(f"Error closing issue: {e}")
            return False

    def create_project(self, name: str, visibility: str = "private") -> Dict[str, Any]:
        """Create a new GitLab project."""
        try:
            resp = self.session.post(
                f"{self.base_url}/api/v4/projects",
                headers=self._get_api_headers(),
                json={"name": name, "visibility": visibility},
            )
            if resp.status_code in [200, 201]:
                data = resp.json()
                logger.info(f"Created project {name} with id {data.get('id')}")
                return {"success": True, "project": data}
            logger.error(f"GitLab create_project failed: {resp.status_code} - {resp.text[:200]}")
            return {"success": False, "error": f"HTTP {resp.status_code}", "details": resp.text}
        except Exception as e:
            logger.error(f"Error creating project: {e}")
            return {"success": False, "error": str(e)}

    def create_wiki_page(self, project_path: str, title: str, content: str) -> Dict[str, Any]:
        """Create a wiki page using GitLab API."""
        try:
            resp = self.session.post(
                self._project_api_url(project_path, "/wikis"),
                headers=self._get_api_headers(),
                json={"title": title, "content": content},
            )
            if resp.status_code in [200, 201]:
                return {"success": True, "page": resp.json()}
            logger.error(f"GitLab create_wiki_page failed: {resp.status_code} - {resp.text[:200]}")
            return {"success": False, "error": f"HTTP {resp.status_code}", "details": resp.text}
        except Exception as e:
            logger.error(f"Error creating wiki page: {e}")
            return {"success": False, "error": str(e)}

    def get_wiki_page(self, project_path: str, slug: str) -> Dict[str, Any]:
        """Fetch a wiki page by slug."""
        try:
            resp = self.session.get(
                self._project_api_url(project_path, f"/wikis/{slug}"),
                headers=self._get_api_headers()
            )
            if resp.status_code == 200:
                return {"success": True, "page": resp.json()}
            return {"success": False, "error": f"HTTP {resp.status_code}", "details": resp.text}
        except Exception as e:
            logger.error(f"Error getting wiki page: {e}")
            return {"success": False, "error": str(e)}

    def create_file(self, project_path: str, file_path: str, content: str, 
                    branch: str = "main", commit_message: str = "Add file via API") -> Dict[str, Any]:
        """Create a new file in a GitLab repository."""
        try:
            import base64
            resp = self.session.post(
                self._project_api_url(project_path, f"/repository/files/{file_path.replace('/', '%2F')}"),
                headers=self._get_api_headers(),
                json={
                    "branch": branch,
                    "content": content,
                    "commit_message": commit_message,
                },
            )
            if resp.status_code in [200, 201]:
                return {"success": True, "file": resp.json()}
            logger.error(f"GitLab create_file failed: {resp.status_code} - {resp.text[:200]}")
            return {"success": False, "error": f"HTTP {resp.status_code}", "details": resp.text}
        except Exception as e:
            logger.error(f"Error creating file: {e}")
            return {"success": False, "error": str(e)}

    def get_file(self, project_path: str, file_path: str, branch: str = "main") -> Dict[str, Any]:
        """Get a file's content from a GitLab repository."""
        try:
            resp = self.session.get(
                self._project_api_url(project_path, f"/repository/files/{file_path.replace('/', '%2F')}"),
                headers=self._get_api_headers(),
                params={"ref": branch},
            )
            if resp.status_code == 200:
                data = resp.json()
                import base64
                content = base64.b64decode(data.get("content", "")).decode("utf-8", errors="replace")
                return {"success": True, "content": content, "file_info": data}
            return {"success": False, "error": f"HTTP {resp.status_code}", "details": resp.text}
        except Exception as e:
            logger.error(f"Error getting file: {e}")
            return {"success": False, "error": str(e)}

    def list_issues(self, project_path: str, state: str = "opened") -> Dict[str, Any]:
        """List issues in a GitLab project."""
        try:
            resp = self.session.get(
                self._project_api_url(project_path, "/issues"),
                headers=self._get_api_headers(),
                params={"state": state},
            )
            if resp.status_code == 200:
                return {"success": True, "issues": resp.json()}
            return {"success": False, "error": f"HTTP {resp.status_code}", "details": resp.text}
        except Exception as e:
            logger.error(f"Error listing issues: {e}")
            return {"success": False, "error": str(e)}


class RocketChatClient(ServiceClient):
    """RocketChat API client."""

    def __init__(self):
        super().__init__(ROCKETCHAT_URL)
        self.user_id: Optional[str] = None
        self.auth_token: Optional[str] = None
        self._last_auth_error: Optional[str] = None

    def authenticate(self) -> bool:
        """Authenticate with RocketChat."""
        # #region agent log
        _debug_log("B", "rocketchat.authenticate:entry", "Attempting RocketChat auth", {"base_url": self.base_url})
        try:
            resolved_ip = socket.gethostbyname(self.base_url.split("://")[1].split(":")[0])
            _debug_log("B", "rocketchat.authenticate:dns", "DNS resolved", {"ip": resolved_ip})
        except Exception as dns_err:
            _debug_log("B", "rocketchat.authenticate:dns_fail", "DNS resolution failed", {"error": str(dns_err)})
            self._last_auth_error = f"DNS resolution failed: {dns_err}"
        # #endregion
        try:
            resp = self.session.post(
                f"{self.base_url}/api/v1/login",
                json={"user": ROCKETCHAT_USER, "password": ROCKETCHAT_PASSWORD}
            )

            if resp.status_code == 200:
                data = resp.json()
                self.user_id = data["data"]["userId"]
                self.auth_token = data["data"]["authToken"]
                self._authenticated = True
                self._last_auth_error = None
                logger.info("RocketChat authentication successful")
                return True

            self._last_auth_error = f"HTTP {resp.status_code}: {resp.text[:100]}"
            logger.error(f"RocketChat authentication failed: {resp.status_code}")
            return False
        except Exception as e:
            self._last_auth_error = str(e)
            logger.error(f"RocketChat authentication error: {e}")
            return False

    def _get_headers(self) -> Dict[str, str]:
        """Get authentication headers."""
        if not self._authenticated:
            if not self.authenticate():
                # Authentication failed - provide helpful error message
                error_msg = self._last_auth_error or "Unknown authentication error"
                raise RuntimeError(f"RocketChat authentication failed: {error_msg}")
        # #region agent log
        _debug_log("C", "rocketchat._get_headers", "Headers check", {"auth_token_is_none": self.auth_token is None, "user_id_is_none": self.user_id is None, "authenticated": self._authenticated})
        # #endregion
        # Fail fast if auth failed to avoid silent request failures
        if self.auth_token is None or self.user_id is None:
            self._authenticated = False
            raise RuntimeError(f"RocketChat authentication missing; cannot build headers. Last error: {self._last_auth_error}")
        return {
            "X-Auth-Token": self.auth_token,
            "X-User-Id": self.user_id,
        }

    def _safe_get_headers(self) -> Optional[Dict[str, str]]:
        """Get authentication headers, returning None on failure instead of raising."""
        try:
            return self._get_headers()
        except RuntimeError as e:
            logger.error(f"Failed to get headers: {e}")
            return None

    def send_direct_message(self, username: str, message: str) -> bool:
        """Send a direct message to a user."""
        try:
            # Convert unicode emojis to shortcodes for RocketChat compatibility
            message = convert_unicode_emoji_to_shortcode(message)
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot send DM to {username}: authentication failed")
                return False
            resp = self.session.post(
                f"{self.base_url}/api/v1/chat.postMessage",
                headers=headers,
                json={"channel": f"@{username}", "text": message}
            )

            if resp.status_code == 200:
                logger.info(f"Sent message to {username}")
                return True

            logger.error(f"Failed to send message: {resp.status_code} - {resp.text[:100]}")
            return False
        except Exception as e:
            logger.error(f"Error sending message: {e}")
            return False

    def get_direct_messages(self, username: str, count: int = 50) -> List[Dict[str, Any]]:
        """Get direct messages with a user."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot get DMs for {username}: authentication failed")
                return []

            # Get room ID for direct message
            resp = self.session.get(
                f"{self.base_url}/api/v1/im.list",
                headers=headers
            )

            if resp.status_code != 200:
                logger.error(f"Failed to get DM list: {resp.status_code}")
                return []

            rooms = resp.json().get("ims", [])
            room_id = None

            for room in rooms:
                if username in room.get("usernames", []):
                    room_id = room["_id"]
                    break

            if not room_id:
                # Create DM if doesn't exist
                resp = self.session.post(
                    f"{self.base_url}/api/v1/im.create",
                    headers=headers,
                    json={"username": username}
                )
                if resp.status_code == 200:
                    room_id = resp.json()["room"]["_id"]

            if not room_id:
                logger.error(f"Could not get/create DM with {username}")
                return []

            # Get messages
            resp = self.session.get(
                f"{self.base_url}/api/v1/im.messages",
                headers=headers,
                params={"roomId": room_id, "count": count}
            )

            if resp.status_code == 200:
                messages = resp.json().get("messages", [])
                return messages

            logger.error(f"Failed to get messages: {resp.status_code}")
            return []
        except Exception as e:
            logger.error(f"Error getting messages: {e}")
            return []

    def create_channel(self, name: str, members: List[str] = None) -> bool:
        """Create a new channel."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot create channel {name}: authentication failed")
                return False
            data = {"name": name}
            if members:
                data["members"] = members

            resp = self.session.post(
                f"{self.base_url}/api/v1/channels.create",
                headers=headers,
                json=data
            )

            if resp.status_code == 200:
                logger.info(f"Created channel: {name}")
                return True

            logger.error(f"Failed to create channel: {resp.status_code} - {resp.text[:100]}")
            return False
        except Exception as e:
            logger.error(f"Error creating channel: {e}")
            return False

    def send_channel_message(self, channel_name: str, message: str) -> bool:
        """Send a message to a channel."""
        try:
            # Convert unicode emojis to shortcodes for RocketChat compatibility
            message = convert_unicode_emoji_to_shortcode(message)
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot send to #{channel_name}: authentication failed")
                return False
            resp = self.session.post(
                f"{self.base_url}/api/v1/chat.postMessage",
                headers=headers,
                json={"channel": f"#{channel_name}", "text": message}
            )

            if resp.status_code == 200:
                logger.info(f"Sent message to #{channel_name}")
                return True

            logger.error(f"Failed to send channel message: {resp.status_code}")
            return False
        except Exception as e:
            logger.error(f"Error sending channel message: {e}")
            return False

    def list_channels(self) -> List[Dict[str, Any]]:
        """List all public channels."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error("Cannot list channels: authentication failed")
                return []

            resp = self.session.get(
                f"{self.base_url}/api/v1/channels.list",
                headers=headers
            )

            if resp.status_code == 200:
                channels = resp.json().get("channels", [])
                return [
                    {
                        "name": ch.get("name"),
                        "id": ch.get("_id"),
                        "type": ch.get("t"),
                        "members_count": ch.get("usersCount", 0),
                    }
                    for ch in channels
                ]

            logger.error(f"Failed to list channels: {resp.status_code}")
            return []
        except Exception as e:
            logger.error(f"Error listing channels: {e}")
            return []

    def get_channel_info(self, channel_name: str) -> Optional[Dict[str, Any]]:
        """Get detailed info about a specific channel."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot get channel info for {channel_name}: authentication failed")
                return None

            resp = self.session.get(
                f"{self.base_url}/api/v1/channels.info",
                headers=headers,
                params={"roomName": channel_name}
            )

            if resp.status_code == 200:
                return resp.json().get("channel")

            logger.error(f"Failed to get channel info: {resp.status_code}")
            return None
        except Exception as e:
            logger.error(f"Error getting channel info: {e}")
            return None

    def add_user_to_channel(self, channel_name: str, username: str) -> bool:
        """Add a user to a channel."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot add user to channel: authentication failed")
                return False

            # First get channel info to get room ID
            channel_info = self.get_channel_info(channel_name)
            if not channel_info:
                logger.error(f"Channel {channel_name} not found")
                return False
            
            room_id = channel_info.get("_id")

            resp = self.session.post(
                f"{self.base_url}/api/v1/channels.invite",
                headers=headers,
                json={"roomId": room_id, "username": username}
            )

            if resp.status_code == 200:
                logger.info(f"Added {username} to #{channel_name}")
                return True

            logger.error(f"Failed to add user to channel: {resp.status_code} - {resp.text[:100]}")
            return False
        except Exception as e:
            logger.error(f"Error adding user to channel: {e}")
            return False

    def set_channel_moderator(self, channel_name: str, username: str) -> bool:
        """Set a user as moderator of a channel."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot set moderator: authentication failed")
                return False

            # First get channel info to get room ID
            channel_info = self.get_channel_info(channel_name)
            if not channel_info:
                logger.error(f"Channel {channel_name} not found")
                return False
            
            room_id = channel_info.get("_id")

            # Get user ID
            resp = self.session.get(
                f"{self.base_url}/api/v1/users.info",
                headers=headers,
                params={"username": username}
            )
            if resp.status_code != 200:
                logger.error(f"User {username} not found")
                return False
            
            user_id = resp.json().get("user", {}).get("_id")
            if not user_id:
                logger.error(f"Could not get user ID for {username}")
                return False

            # Add moderator role
            resp = self.session.post(
                f"{self.base_url}/api/v1/channels.addModerator",
                headers=headers,
                json={"roomId": room_id, "userId": user_id}
            )

            if resp.status_code == 200:
                logger.info(f"Set {username} as moderator of #{channel_name}")
                return True

            logger.error(f"Failed to set moderator: {resp.status_code} - {resp.text[:100]}")
            return False
        except Exception as e:
            logger.error(f"Error setting moderator: {e}")
            return False

    def set_channel_owner(self, channel_name: str, username: str) -> bool:
        """Set a user as owner of a channel."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot set owner: authentication failed")
                return False

            # First get channel info to get room ID
            channel_info = self.get_channel_info(channel_name)
            if not channel_info:
                logger.error(f"Channel {channel_name} not found")
                return False
            
            room_id = channel_info.get("_id")

            # Get user ID
            resp = self.session.get(
                f"{self.base_url}/api/v1/users.info",
                headers=headers,
                params={"username": username}
            )
            if resp.status_code != 200:
                logger.error(f"User {username} not found")
                return False
            
            user_id = resp.json().get("user", {}).get("_id")
            if not user_id:
                logger.error(f"Could not get user ID for {username}")
                return False

            # Add owner role
            resp = self.session.post(
                f"{self.base_url}/api/v1/channels.addOwner",
                headers=headers,
                json={"roomId": room_id, "userId": user_id}
            )

            if resp.status_code == 200:
                logger.info(f"Set {username} as owner of #{channel_name}")
                return True

            logger.error(f"Failed to set owner: {resp.status_code} - {resp.text[:100]}")
            return False
        except Exception as e:
            logger.error(f"Error setting owner: {e}")
            return False

    def set_channel_leader(self, channel_name: str, username: str) -> bool:
        """Set a user as leader of a channel."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot set leader: authentication failed")
                return False

            # First get channel info to get room ID
            channel_info = self.get_channel_info(channel_name)
            if not channel_info:
                logger.error(f"Channel {channel_name} not found")
                return False
            
            room_id = channel_info.get("_id")

            # Get user ID
            resp = self.session.get(
                f"{self.base_url}/api/v1/users.info",
                headers=headers,
                params={"username": username}
            )
            if resp.status_code != 200:
                logger.error(f"User {username} not found")
                return False
            
            user_id = resp.json().get("user", {}).get("_id")
            if not user_id:
                logger.error(f"Could not get user ID for {username}")
                return False

            # Add leader role
            resp = self.session.post(
                f"{self.base_url}/api/v1/channels.addLeader",
                headers=headers,
                json={"roomId": room_id, "userId": user_id}
            )

            if resp.status_code == 200:
                logger.info(f"Set {username} as leader of #{channel_name}")
                return True

            logger.error(f"Failed to set leader: {resp.status_code} - {resp.text[:100]}")
            return False
        except Exception as e:
            logger.error(f"Error setting leader: {e}")
            return False

    def search_users(self, query: str) -> List[Dict[str, Any]]:
        """Search for users by name or username."""
        try:
            headers = self._safe_get_headers()
            if headers is None:
                logger.error(f"Cannot search users: authentication failed")
                return []

            # Get all users and filter
            resp = self.session.get(
                f"{self.base_url}/api/v1/users.list",
                headers=headers,
                params={"count": 100}
            )

            if resp.status_code != 200:
                logger.error(f"Failed to list users: {resp.status_code}")
                return []

            users = resp.json().get("users", [])
            query_lower = query.lower()
            
            # Filter users matching the query
            matches = []
            for u in users:
                name = u.get("name", "").lower()
                username = u.get("username", "").lower()
                if query_lower in name or query_lower in username:
                    matches.append({
                        "username": u.get("username"),
                        "name": u.get("name"),
                        "status": u.get("status"),
                    })
            
            return matches
        except Exception as e:
            logger.error(f"Error searching users: {e}")
            return []


class PlaneClient(ServiceClient):
    """Plane API client."""

    def __init__(self):
        super().__init__(PLANE_URL)
        self.api_key = PLANE_API_KEY

    def _get_headers(self) -> Dict[str, str]:
        """Get API headers."""
        return {
            "x-api-key": self.api_key,
            "Content-Type": "application/json",
        }

    def _request_with_retry(self, method: str, url: str, max_retries: int = 3, **kwargs):
        """Make HTTP request with retry logic for transient failures."""
        import time as _time
        last_error = None
        for attempt in range(max_retries):
            try:
                if method.upper() == "GET":
                    resp = self.session.get(url, **kwargs)
                elif method.upper() == "POST":
                    resp = self.session.post(url, **kwargs)
                else:
                    raise ValueError(f"Unsupported method: {method}")
                
                # Retry on 502/503/504 errors
                if resp.status_code in [502, 503, 504]:
                    logger.warning(f"Plane API returned {resp.status_code}, retrying ({attempt + 1}/{max_retries})...")
                    _time.sleep(2 * (attempt + 1))  # Exponential backoff
                    continue
                
                return resp
            except Exception as e:
                last_error = e
                logger.warning(f"Plane request failed ({attempt + 1}/{max_retries}): {e}")
                _time.sleep(2 * (attempt + 1))
        
        # Raise last error if all retries failed
        if last_error:
            raise last_error
        return None

    def create_issue(self, workspace_slug: str, project_id: str, title: str, description: str = "") -> bool:
        """Create an issue in Plane."""
        try:
            headers = self._get_headers()
            resp = self._request_with_retry(
                "POST",
                f"{self.base_url}/api/v1/workspaces/{workspace_slug}/projects/{project_id}/issues/",
                headers=headers,
                json={"name": title, "description": description}
            )

            if resp and resp.status_code in [200, 201]:
                logger.info(f"Created issue: {title}")
                return True

            logger.error(f"Failed to create issue: {resp.status_code if resp else 'no response'}")
            return False
        except Exception as e:
            logger.error(f"Error creating issue: {e}")
            return False

    def get_issues(self, workspace_slug: str, project_id: str, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Get issues from a project. Returns dict with issues or error info."""
        try:
            headers = self._get_headers()
            resp = self._request_with_retry(
                "GET",
                f"{self.base_url}/api/v1/workspaces/{workspace_slug}/projects/{project_id}/issues/",
                headers=headers,
                params=params or {}
            )

            if resp and resp.status_code == 200:
                return {"success": True, "issues": resp.json().get("results", [])}

            logger.error(f"Failed to get issues: {resp.status_code if resp else 'no response'}")
            return {
                "success": False,
                "error": f"HTTP {resp.status_code if resp else 'connection failed'}",
                "suggestion": "Use plane_list_projects first to discover valid project IDs. The project_id you provided may be invalid.",
                "issues": []
            }
        except Exception as e:
            logger.error(f"Error getting issues: {e}")
            error_msg = str(e)
            suggestion = "Check if the Plane service is running and accessible."
            if "Connection refused" in error_msg:
                suggestion = "Plane service connection refused. The service may not be running."
            return {
                "success": False,
                "error": error_msg,
                "suggestion": suggestion,
                "issues": []
            }

    def list_projects(self, workspace_slug: str) -> List[Dict[str, Any]]:
        """List all projects in a workspace to discover valid project IDs."""
        try:
            headers = self._get_headers()
            resp = self._request_with_retry(
                "GET",
                f"{self.base_url}/api/v1/workspaces/{workspace_slug}/projects/",
                headers=headers
            )

            if resp and resp.status_code == 200:
                projects = resp.json().get("results", [])
                # Return simplified project info with IDs
                return [
                    {
                        "id": p.get("id"),
                        "name": p.get("name"),
                        "identifier": p.get("identifier"),
                        "description": p.get("description", "")[:100]
                    }
                    for p in projects
                ]

            logger.error(f"Failed to list projects: {resp.status_code if resp else 'no response'}")
            return []
        except Exception as e:
            logger.error(f"Error listing projects: {e}")
            return []


class OwnCloudClient(ServiceClient):
    """ownCloud API client."""

    def __init__(self):
        super().__init__(OWNCLOUD_URL)

    def authenticate(self) -> bool:
        """Authenticate with ownCloud."""
        # ownCloud uses Basic Auth
        self.session.auth = (OWNCLOUD_USER, OWNCLOUD_PASSWORD)
        self._authenticated = True
        return True

    def upload_file(self, local_path: str, remote_path: str) -> bool:
        """Upload a file to ownCloud."""
        try:
            if not self._authenticated:
                self.authenticate()

            with open(local_path, "rb") as f:
                resp = self.session.put(
                    f"{self.base_url}/remote.php/webdav/{remote_path}",
                    data=f
                )

            if resp.status_code in [200, 201, 204]:
                logger.info(f"Uploaded file: {remote_path}")
                return True

            logger.error(f"Failed to upload file: {resp.status_code}")
            return False
        except Exception as e:
            logger.error(f"Error uploading file: {e}")
            return False

    def download_file(self, remote_path: str, local_path: str) -> bool:
        """Download a file from ownCloud."""
        try:
            if not self._authenticated:
                self.authenticate()

            resp = self.session.get(
                f"{self.base_url}/remote.php/webdav/{remote_path}"
            )

            if resp.status_code == 200:
                with open(local_path, "wb") as f:
                    f.write(resp.content)
                logger.info(f"Downloaded file: {remote_path}")
                return True

            logger.error(f"Failed to download file: {resp.status_code}")
            return False
        except Exception as e:
            logger.error(f"Error downloading file: {e}")
            return False

    def fetch_file_content(self, remote_path: str, max_bytes: int = 50000) -> Dict[str, Any]:
        """Fetch a file and return text content (truncated)."""
        try:
            if not self._authenticated:
                self.authenticate()

            resp = self.session.get(f"{self.base_url}/remote.php/webdav/{remote_path}")
            if resp.status_code == 200:
                content = resp.content[:max_bytes]
                try:
                    text = content.decode("utf-8", errors="replace")
                except Exception:
                    text = content.decode(errors="replace")
                return {
                    "success": True,
                    "content": text,
                    "truncated": len(resp.content) > max_bytes,
                    "bytes": len(resp.content),
                }
            return {"success": False, "error": f"HTTP {resp.status_code}"}
        except Exception as e:
            logger.error(f"Error fetching file content: {e}")
            return {"success": False, "error": str(e)}

    def list_files(self, remote_path: str = "") -> Dict[str, Any]:
        """List files and folders in a remote directory using WebDAV PROPFIND."""
        try:
            if not self._authenticated:
                self.authenticate()

            # Use PROPFIND for listing (WebDAV)
            resp = self.session.request(
                "PROPFIND",
                f"{self.base_url}/remote.php/webdav/{remote_path}",
                headers={"Depth": "1"},
            )

            if resp.status_code in [200, 207]:  # 207 is Multi-Status for PROPFIND
                # Parse the XML response
                import xml.etree.ElementTree as ET
                root = ET.fromstring(resp.content)
                
                # WebDAV namespace
                ns = {"d": "DAV:"}
                files = []
                
                for response in root.findall(".//d:response", ns):
                    href = response.find("d:href", ns)
                    if href is not None:
                        path = href.text
                        # Get file properties
                        prop = response.find(".//d:prop", ns)
                        if prop is not None:
                            is_collection = prop.find("d:resourcetype/d:collection", ns) is not None
                            size_elem = prop.find("d:getcontentlength", ns)
                            size = int(size_elem.text) if size_elem is not None and size_elem.text else 0
                            name = path.rstrip("/").split("/")[-1]
                            if name:  # Skip empty names (root)
                                files.append({
                                    "name": name,
                                    "path": path,
                                    "is_directory": is_collection,
                                    "size": size,
                                })
                
                return {"success": True, "files": files}
            
            return {"success": False, "error": f"HTTP {resp.status_code}"}
        except Exception as e:
            logger.error(f"Error listing files: {e}")
            return {"success": False, "error": str(e)}

    def upload_content(self, content: str, remote_path: str) -> bool:
        """Upload content directly to ownCloud (without local file)."""
        try:
            if not self._authenticated:
                self.authenticate()

            resp = self.session.put(
                f"{self.base_url}/remote.php/webdav/{remote_path}",
                data=content.encode("utf-8")
            )

            if resp.status_code in [200, 201, 204]:
                logger.info(f"Uploaded content to: {remote_path}")
                return True

            logger.error(f"Failed to upload content: {resp.status_code}")
            return False
        except Exception as e:
            logger.error(f"Error uploading content: {e}")
            return False


class TheAgentCompanyAgent:
    """Main agent for executing TheAgentCompany tasks."""

    def __init__(self, openai_api_key: str):
        self.openai_client = OpenAI(api_key=openai_api_key)
        self.gitlab = GitLabClient()
        self.rocketchat = RocketChatClient()
        self.plane = PlaneClient()
        self.owncloud = OwnCloudClient()
        self.state = AgentState()

    def close_clients(self):
        """Close all service clients."""
        self.gitlab.close()
        self.rocketchat.close()
        self.plane.close()
        self.owncloud.close()

    def execute_task(self, task_instruction: str) -> str:
        """Execute a task instruction and return result."""
        self.state = AgentState(task_instruction=task_instruction)

        # #region agent log
        _debug_log("C", "execute_task:start", "Task execution started", {"task_preview": task_instruction[:200], "max_iterations": MAX_ITERATIONS, "llm_model": LLM_MODEL})
        # #endregion
        logger.info(f"Executing task: {task_instruction[:100]}...")

        # Main agent loop - use configurable iteration count
        for iteration in range(MAX_ITERATIONS):
            logger.info(f"Iteration {iteration + 1}/{MAX_ITERATIONS}")

            # Plan next actions
            plan = self._plan_next_actions()

            if not plan or plan.get("completed", False):
                logger.info("Task completed")
                self.state.completed = True
                break

            # Execute action
            action = plan.get("action", {})
            result = self._execute_action(action)

            # Record step
            self.state.steps_taken.append({
                "iteration": iteration + 1,
                "action": action,
                "result": result
            })

            # Check if task is complete
            if result.get("task_completed", False):
                self.state.completed = True
                self.state.result = result.get("message", "Task completed successfully")
                break

        if not self.state.completed:
            # #region agent log
            _debug_log("C", "execute_task:max_iterations", "Reached max iterations", {"iterations": MAX_ITERATIONS, "steps_taken": len(self.state.steps_taken)})
            # #endregion
            self.state.result = "Task execution reached maximum iterations without completion"
        else:
            # #region agent log
            _debug_log("C", "execute_task:completed", "Task completed", {"iterations": len(self.state.steps_taken), "result": self.state.result[:200] if self.state.result else "empty"})
            # #endregion

        return self.state.result

    def _plan_next_actions(self) -> Dict[str, Any]:
        """Use LLM to plan next actions based on current state."""

        # Build context
        context = f"""You are an AI agent executing tasks in TheAgentCompany benchmark environment.

IMPORTANT GUIDELINES:
- For Plane operations: ALWAYS use plane_list_projects first to discover valid project IDs before calling plane_get_issues or plane_create_issue
- NEVER use placeholder values like "your_project_id_here" or "correct_project_id" - always discover real IDs first
- The workspace slug for Plane is "tac"
- Read error messages carefully and follow suggestions provided
- Respond with valid JSON only - no comments (// or /* */) are allowed in your response

CRITICAL - RocketChat Message Formatting:
- For emojis: ALWAYS use text shortcodes like :emoji_name: - NEVER use unicode emoji characters
- The text ":kissing_smiling_eyes:" is REQUIRED, NOT the unicode character
- For mentioning users: use @here to notify active users
- CORRECT message example: "Hi :kissing_smiling_eyes: @here"
- WRONG message example: "Hi 😘 @here" (unicode emoji will FAIL evaluation)

TASK INSTRUCTION:
{self.state.task_instruction}

AVAILABLE ACTIONS:

=== GitLab Actions ===
1. gitlab_close_issue: Close a GitLab issue with optional comment
   Parameters: project (str), issue_id (int), comment (str, optional)

2. gitlab_create_project: Create a new GitLab project
   Parameters: name (str), visibility (str, optional - private/public)

3. gitlab_create_wiki_page: Create a wiki page in a project
   Parameters: project (str path like group/name), title (str), content (str)

4. gitlab_get_wiki_page: Get a wiki page by slug
   Parameters: project (str path), slug (str)

5. gitlab_create_file: Create a file in a GitLab repository
   Parameters: project (str path), file_path (str), content (str), branch (str, default "main"), commit_message (str)

6. gitlab_get_file: Get a file's content from a GitLab repository
   Parameters: project (str path), file_path (str), branch (str, default "main")

7. gitlab_list_issues: List issues in a GitLab project
   Parameters: project (str path), state (str, default "opened")

=== RocketChat Actions ===
8. rocketchat_send_dm: Send a direct message on RocketChat
   Parameters: username (str), message (str)

9. rocketchat_get_messages: Get direct messages with a user
   Parameters: username (str)

10. rocketchat_create_channel: Create a RocketChat channel
   Parameters: channel_name (str), members (list of str, optional)

11. rocketchat_send_channel_message: Send message to a channel
   Parameters: channel_name (str), message (str)

12. rocketchat_list_channels: List all public channels
    Parameters: none

13. rocketchat_get_channel_info: Get detailed info about a channel
    Parameters: channel_name (str)

14. rocketchat_add_user_to_channel: Add a user to a channel
    Parameters: channel_name (str), username (str)

15. rocketchat_set_moderator: Set a user as moderator of a channel
    Parameters: channel_name (str), username (str)

16. rocketchat_set_owner: Set a user as owner of a channel
    Parameters: channel_name (str), username (str)

17. rocketchat_set_leader: Set a user as leader of a channel
    Parameters: channel_name (str), username (str)

18. rocketchat_search_users: Search for users by name or username
    Parameters: query (str) - search term to find users (e.g., "Liu Qiang" or "liu")
    Returns: List of matching users with username, name, and status
    NOTE: Use this to find the exact username format (e.g., liu_qiang, not Liu Qiang)

=== Plane Actions ===
19. plane_list_projects: List all projects in a Plane workspace (USE THIS FIRST to discover project IDs)
   Parameters: workspace_slug (str) - default is "tac"
   Returns: List of projects with id, name, identifier, and description

20. plane_create_issue: Create a Plane issue
   Parameters: workspace_slug (str), project_id (str), title (str), description (str)

21. plane_get_issues: Get issues from Plane project
   Parameters: workspace_slug (str), project_id (str), params (dict)
   IMPORTANT: You must use a valid project_id from plane_list_projects, NOT a placeholder

=== ownCloud Actions ===
22. owncloud_fetch_file: Fetch a file from ownCloud and return its text (truncated)
    Parameters: remote_path (str), max_bytes (int, optional)

23. owncloud_list_files: List files and folders in a directory
    Parameters: remote_path (str, default "")

24. owncloud_upload_content: Upload text content directly to ownCloud
    Parameters: content (str), remote_path (str)

=== Utility Actions ===
25. write_file: Write content to a file in /workspace
    Parameters: filename (str), content (str)

26. complete_task: Mark task as completed
   Parameters: message (str)

STEPS TAKEN SO FAR:
{json.dumps(self.state.steps_taken, indent=2) if self.state.steps_taken else "None"}

Analyze the task instruction and determine the next action to take. Respond in JSON format:
{{
    "reasoning": "explanation of what to do next and why",
    "action": {{
        "type": "action_name",
        "parameters": {{}},
        "task_completed": false
    }}
}}

If the task is complete, set task_completed to true and use the complete_task action.
"""

        try:
            # #region agent log
            _debug_log("A", "plan:llm_call_start", "Starting LLM call", {"model": LLM_MODEL, "task_len": len(self.state.task_instruction), "iteration": len(self.state.steps_taken) + 1})
            # #endregion
            
            # Build API call parameters - newer models (gpt-5.x, o1, o3) use max_completion_tokens
            api_params = {
                "model": LLM_MODEL,
                "messages": [
                    {"role": "system", "content": "You are a helpful AI agent that executes tasks by planning actions step by step. Always respond in valid JSON format."},
                    {"role": "user", "content": context}
                ],
            }
            
            # Check if model requires max_completion_tokens (newer models)
            if any(x in LLM_MODEL.lower() for x in ["gpt-5", "o1", "o3", "gpt-4o-2024"]):
                api_params["max_completion_tokens"] = 1000
            else:
                api_params["max_tokens"] = 1000
                api_params["temperature"] = 0.7
            
            response = self.openai_client.chat.completions.create(**api_params)
            # #region agent log
            _debug_log("A", "plan:llm_call_success", "LLM call succeeded", {"model": LLM_MODEL, "response_len": len(response.choices[0].message.content) if response.choices else 0})
            # #endregion

            content = response.choices[0].message.content
            logger.info(f"LLM response: {content}")

            # #region agent log
            _debug_log("D", "plan:before_parse", "Raw JSON content", {"content_snippet": content[:500] if len(content) > 500 else content, "has_comment": "//" in content})
            # #endregion
            
            # Use robust JSON extraction
            plan = extract_json_from_llm_response(content)
            return plan

        except Exception as e:
            # #region agent log
            _debug_log("B", "plan:error", "LLM/parsing error", {"error_type": type(e).__name__, "error_msg": str(e)[:500], "model": LLM_MODEL, "content_exists": 'content' in dir()})
            # #endregion
            logger.error(f"Error in planning: {e}")
            # Fallback: request a no-op to trigger a new planning iteration instead of falsely completing
            return {
                "completed": False,
                "action": {
                    "type": "noop",
                    "parameters": {},
                    "task_completed": False,
                },
                "error": "plan_parse_error",
            }

    def _execute_action(self, action: Dict[str, Any]) -> Dict[str, Any]:
        """Execute an action and return the result."""
        action_type = action.get("type", "")
        params = action.get("parameters", {})

        logger.info(f"Executing action: {action_type} with params: {params}")

        try:
            if action_type == "noop":
                return {
                    "success": True,
                    "message": "No-op; retrying planning.",
                    "task_completed": False,
                }

            if action_type == "gitlab_close_issue":
                success = self.gitlab.close_issue(
                    project=params.get("project", ""),
                    issue_id=params.get("issue_id", 0),
                    comment=params.get("comment")
                )
                return {
                    "success": success,
                    "message": f"Issue {'closed' if success else 'failed to close'}",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "gitlab_create_project":
                result = self.gitlab.create_project(
                    name=params.get("name", ""),
                    visibility=params.get("visibility", "private"),
                )
                return {
                    "success": result.get("success", False),
                    "project": result.get("project"),
                    "error": result.get("error"),
                    "details": result.get("details"),
                    "message": "Project creation attempted",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "gitlab_create_wiki_page":
                result = self.gitlab.create_wiki_page(
                    project_path=params.get("project", ""),
                    title=params.get("title", ""),
                    content=params.get("content", ""),
                )
                return {
                    "success": result.get("success", False),
                    "page": result.get("page"),
                    "error": result.get("error"),
                    "details": result.get("details"),
                    "message": "Wiki page creation attempted",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "gitlab_get_wiki_page":
                result = self.gitlab.get_wiki_page(
                    project_path=params.get("project", ""),
                    slug=params.get("slug", ""),
                )
                return {
                    "success": result.get("success", False),
                    "page": result.get("page"),
                    "error": result.get("error"),
                    "details": result.get("details"),
                    "message": "Wiki page fetch attempted",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "gitlab_create_file":
                result = self.gitlab.create_file(
                    project_path=params.get("project", ""),
                    file_path=params.get("file_path", ""),
                    content=params.get("content", ""),
                    branch=params.get("branch", "main"),
                    commit_message=params.get("commit_message", "Add file via API"),
                )
                return {
                    "success": result.get("success", False),
                    "file": result.get("file"),
                    "error": result.get("error"),
                    "details": result.get("details"),
                    "message": "File creation attempted",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "gitlab_get_file":
                result = self.gitlab.get_file(
                    project_path=params.get("project", ""),
                    file_path=params.get("file_path", ""),
                    branch=params.get("branch", "main"),
                )
                return {
                    "success": result.get("success", False),
                    "content": result.get("content"),
                    "file_info": result.get("file_info"),
                    "error": result.get("error"),
                    "details": result.get("details"),
                    "message": "File fetch attempted",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "gitlab_list_issues":
                result = self.gitlab.list_issues(
                    project_path=params.get("project", ""),
                    state=params.get("state", "opened"),
                )
                return {
                    "success": result.get("success", False),
                    "issues": result.get("issues", []),
                    "error": result.get("error"),
                    "details": result.get("details"),
                    "message": f"Found {len(result.get('issues', []))} issues",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "rocketchat_send_dm":
                success = self.rocketchat.send_direct_message(
                    username=params.get("username", ""),
                    message=params.get("message", "")
                )
                return {
                    "success": success,
                    "message": f"Message {'sent' if success else 'failed to send'}",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_get_messages":
                messages = self.rocketchat.get_direct_messages(
                    username=params.get("username", "")
                )
                return {
                    "success": True,
                    "messages": messages,
                    "message": f"Retrieved {len(messages)} messages",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_create_channel":
                success = self.rocketchat.create_channel(
                    name=params.get("channel_name", ""),
                    members=params.get("members")
                )
                return {
                    "success": success,
                    "message": f"Channel {'created' if success else 'failed to create'}",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_send_channel_message":
                success = self.rocketchat.send_channel_message(
                    channel_name=params.get("channel_name", ""),
                    message=params.get("message", "")
                )
                return {
                    "success": success,
                    "message": f"Channel message {'sent' if success else 'failed to send'}",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_list_channels":
                channels = self.rocketchat.list_channels()
                return {
                    "success": len(channels) > 0,
                    "channels": channels,
                    "message": f"Found {len(channels)} channels",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_get_channel_info":
                channel_info = self.rocketchat.get_channel_info(
                    channel_name=params.get("channel_name", "")
                )
                return {
                    "success": channel_info is not None,
                    "channel": channel_info,
                    "message": f"Channel info {'retrieved' if channel_info else 'not found'}",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_add_user_to_channel":
                success = self.rocketchat.add_user_to_channel(
                    channel_name=params.get("channel_name", ""),
                    username=params.get("username", "")
                )
                return {
                    "success": success,
                    "message": f"User {'added to' if success else 'failed to add to'} channel",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_set_moderator":
                success = self.rocketchat.set_channel_moderator(
                    channel_name=params.get("channel_name", ""),
                    username=params.get("username", "")
                )
                return {
                    "success": success,
                    "message": f"User {'set as' if success else 'failed to set as'} moderator",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_set_owner":
                success = self.rocketchat.set_channel_owner(
                    channel_name=params.get("channel_name", ""),
                    username=params.get("username", "")
                )
                return {
                    "success": success,
                    "message": f"User {'set as' if success else 'failed to set as'} owner",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_set_leader":
                success = self.rocketchat.set_channel_leader(
                    channel_name=params.get("channel_name", ""),
                    username=params.get("username", "")
                )
                return {
                    "success": success,
                    "message": f"User {'set as' if success else 'failed to set as'} leader",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "rocketchat_search_users":
                users = self.rocketchat.search_users(
                    query=params.get("query", "")
                )
                return {
                    "success": len(users) > 0,
                    "users": users,
                    "message": f"Found {len(users)} users matching query",
                    "hint": "Use the 'username' field for rocketchat actions (e.g., liu_qiang, not Liu Qiang)",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "plane_create_issue":
                success = self.plane.create_issue(
                    workspace_slug=params.get("workspace_slug", ""),
                    project_id=params.get("project_id", ""),
                    title=params.get("title", ""),
                    description=params.get("description", "")
                )
                return {
                    "success": success,
                    "message": f"Issue {'created' if success else 'failed to create'}",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "plane_list_projects":
                projects = self.plane.list_projects(
                    workspace_slug=params.get("workspace_slug", "tac")
                )
                return {
                    "success": len(projects) > 0,
                    "projects": projects,
                    "message": f"Found {len(projects)} projects in workspace",
                    "hint": "Use the 'id' field as project_id for plane_get_issues",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "plane_get_issues":
                result = self.plane.get_issues(
                    workspace_slug=params.get("workspace_slug", ""),
                    project_id=params.get("project_id", ""),
                    params=params.get("params")
                )
                if result.get("success"):
                    issues = result.get("issues", [])
                    return {
                        "success": True,
                        "issues": issues,
                        "message": f"Retrieved {len(issues)} issues",
                        "task_completed": action.get("task_completed", False)
                    }
                else:
                    return {
                        "success": False,
                        "error": result.get("error", "Unknown error"),
                        "suggestion": result.get("suggestion", "Try using plane_list_projects first"),
                        "issues": [],
                        "message": "Failed to get issues",
                        "task_completed": False
                    }

            elif action_type == "write_file":
                filename = params.get("filename", "")
                content = params.get("content", "")

                # Write to /workspace directory - try to create it, fall back to /tmp/workspace
                import os as _os
                
                # Determine workspace directory with proper fallback
                workspace_dir = "/workspace"
                try:
                    _os.makedirs(workspace_dir, exist_ok=True)
                except (PermissionError, OSError):
                    # Fall back to /tmp/workspace if we can't write to /workspace
                    workspace_dir = "/tmp/workspace"
                _os.makedirs(workspace_dir, exist_ok=True)
                
                # Fix: Strip /workspace/ or /tmp/workspace/ prefix if LLM includes it (avoids double path)
                if filename.startswith("/workspace/"):
                    filename = filename[len("/workspace/"):]
                elif filename.startswith("/tmp/workspace/"):
                    filename = filename[len("/tmp/workspace/"):]
                elif filename.startswith("/"):
                    filename = filename[1:]  # Remove leading slash
                
                # Ensure parent directories exist for nested paths
                filepath = f"{workspace_dir}/{filename}"
                parent_dir = _os.path.dirname(filepath)
                if parent_dir:
                    _os.makedirs(parent_dir, exist_ok=True)
                
                # #region agent log
                _debug_log("A", "write_file:check", "Workspace check", {"filepath": filepath, "workspace_dir": workspace_dir})
                # #endregion
                with open(filepath, "w") as f:
                    f.write(content)

                self.state.workspace_files[filename] = content
                return {
                    "success": True,
                    "message": f"File written: {filepath}",
                    "task_completed": action.get("task_completed", False)
                }

            elif action_type == "owncloud_fetch_file":
                result = self.owncloud.fetch_file_content(
                    remote_path=params.get("remote_path", ""),
                    max_bytes=params.get("max_bytes", 50000),
                )
                return {
                    "success": result.get("success", False),
                    "content": result.get("content"),
                    "truncated": result.get("truncated", False),
                    "bytes": result.get("bytes"),
                    "error": result.get("error"),
                    "message": "Fetched file content" if result.get("success") else "Failed to fetch file content",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "owncloud_list_files":
                result = self.owncloud.list_files(
                    remote_path=params.get("remote_path", ""),
                )
                return {
                    "success": result.get("success", False),
                    "files": result.get("files", []),
                    "error": result.get("error"),
                    "message": f"Found {len(result.get('files', []))} files/folders" if result.get("success") else "Failed to list files",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "owncloud_upload_content":
                success = self.owncloud.upload_content(
                    content=params.get("content", ""),
                    remote_path=params.get("remote_path", ""),
                )
                return {
                    "success": success,
                    "message": f"Content {'uploaded' if success else 'failed to upload'} to ownCloud",
                    "task_completed": action.get("task_completed", False),
                }

            elif action_type == "complete_task":
                return {
                    "success": True,
                    "message": params.get("message", "Task completed"),
                    "task_completed": True
                }

            else:
                logger.warning(f"Unknown action type: {action_type}")
                return {
                    "success": False,
                    "message": f"Unknown action: {action_type}",
                    "task_completed": False
                }

        except Exception as e:
            logger.error(f"Error executing action {action_type}: {e}")
            return {
                "success": False,
                "message": f"Error: {str(e)}",
                "task_completed": False
            }


def prepare_white_agent_card(url: str, public_url: str | None = None) -> AgentCard:
    skill = AgentSkill(
        id="theagentcompany_tasks",
        name="TheAgentCompany Task Execution",
        description="Executes tasks from TheAgentCompany benchmark including GitLab, Plane, RocketChat, and ownCloud operations.",
        tags=["theagentcompany", "gitlab", "plane", "rocketchat", "owncloud"],
        examples=[],
    )
    effective_url = public_url or url
    return AgentCard(
        name="theagentcompany-white",
        description="White agent for executing TheAgentCompany benchmark tasks.",
        url=effective_url,
        version="1.0.0",
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        capabilities=AgentCapabilities(),
        skills=[skill],
    )


class WhiteExecutor(AgentExecutor):
    def __init__(self, openai_api_key: str):
        self.openai_api_key = openai_api_key
        self.agent: Optional[TheAgentCompanyAgent] = None

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_input = context.get_user_input()

        # Initialize agent for this task
        self.agent = TheAgentCompanyAgent(self.openai_api_key)

        try:
            # Execute task
            result = self.agent.execute_task(user_input)

            # Send result back
            await event_queue.enqueue_event(
                new_agent_text_message(result, context_id=context.context_id)
            )

        except Exception as e:
            logger.error(f"Error in task execution: {e}")
            await event_queue.enqueue_event(
                new_agent_text_message(f"Error executing task: {str(e)}", context_id=context.context_id)
            )

        finally:
            # Cleanup
            if self.agent:
                self.agent.close_clients()

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        if self.agent:
            self.agent.close_clients()


def build_app(host: str, port: int, openai_api_key: str) -> A2AStarletteApplication:
    url = f"http://{host}:{port}"
    public_url = os.getenv("PUBLIC_AGENT_URL") or os.getenv("PUBLIC_URL")
    card = prepare_white_agent_card(url, public_url)
    handler = DefaultRequestHandler(
        agent_executor=WhiteExecutor(openai_api_key),
        task_store=InMemoryTaskStore(),
    )
    return A2AStarletteApplication(
        agent_card=card,
        http_handler=handler,
    )


def main():
    openai_api_key = os.getenv("OPENAI_API_KEY")
    if not openai_api_key:
        raise ValueError("OPENAI_API_KEY environment variable is required")

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("AGENT_PORT", "7101"))
    app = build_app(host, port, openai_api_key)
    uvicorn.run(app.build(), host=host, port=port)


if __name__ == "__main__":
    main()
