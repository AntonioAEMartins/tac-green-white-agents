"""
PM Tasks Service Verifiers - Service client wrappers for checkpoint verification.

This module provides verifier classes for each service used in TheAgentCompany:
- RocketChatVerifier: Verify RocketChat channels, messages, users
- PlaneVerifier: Verify Plane projects, issues, assignments
- GitLabVerifier: Verify GitLab projects, issues, files, wikis
- OwnCloudVerifier: Verify ownCloud files and content
"""

import os
from typing import Any, Dict, List, Optional

import requests

from pm_tasks.base import (
    ROCKETCHAT_URL,
    ROCKETCHAT_USER,
    ROCKETCHAT_PASSWORD,
    PLANE_URL,
    PLANE_WORKSPACE,
    GITLAB_URL,
    GITLAB_TOKEN,
    OWNCLOUD_URL,
    OWNCLOUD_USER,
    OWNCLOUD_PASSWORD,
)


# =============================================================================
# RocketChat Verifier
# =============================================================================

class RocketChatVerifier:
    """
    Verify RocketChat state for checkpoint evaluation.
    
    Provides methods to check:
    - Channel existence
    - User membership in channels
    - Message existence and content
    - Direct message history
    - Channel ownership and roles
    """
    
    def __init__(
        self,
        url: str = ROCKETCHAT_URL,
        user: str = ROCKETCHAT_USER,
        password: str = ROCKETCHAT_PASSWORD
    ):
        self.url = url.rstrip("/")
        self.user = user
        self.password = password
        self.auth_token: Optional[str] = None
        self.user_id: Optional[str] = None
        self._login()
    
    def _login(self) -> bool:
        """Login to RocketChat and store auth tokens."""
        try:
            resp = requests.post(
                f"{self.url}/api/v1/login",
                json={"user": self.user, "password": self.password},
                timeout=10
            )
            
            if resp.status_code == 200:
                data = resp.json()
                if data.get("status") == "success":
                    self.auth_token = data["data"]["authToken"]
                    self.user_id = data["data"]["userId"]
                    return True
        except Exception:
            pass
        return False
    
    def _get_headers(self) -> Dict[str, str]:
        """Get authentication headers."""
        return {
            "X-Auth-Token": self.auth_token or "",
            "X-User-Id": self.user_id or ""
        }
    
    def channel_exists(self, channel_name: str) -> bool:
        """Check if a channel exists."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/channels.info",
                params={"roomName": channel_name},
                headers=self._get_headers(),
                timeout=10
            )
            return resp.status_code == 200 and resp.json().get("success", False)
        except Exception:
            return False
    
    def get_channel_id(self, channel_name: str) -> Optional[str]:
        """Get channel ID by name."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/channels.info",
                params={"roomName": channel_name},
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("success"):
                    return data["channel"]["_id"]
        except Exception:
            pass
        return None
    
    def user_in_channel(self, channel_name: str, username: str) -> bool:
        """Check if a user is a member of a channel."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/channels.members",
                params={"roomName": channel_name},
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                data = resp.json()
                members = data.get("members", [])
                return any(m.get("username") == username for m in members)
        except Exception:
            pass
        return False
    
    def get_channel_messages(self, channel_name: str, count: int = 50) -> List[Dict]:
        """Get messages from a channel."""
        try:
            channel_id = self.get_channel_id(channel_name)
            if not channel_id:
                return []
            
            resp = requests.get(
                f"{self.url}/api/v1/channels.history",
                params={"roomId": channel_id, "count": count},
                headers=self._get_headers(),
                timeout=10
            )
            
            if resp.status_code == 200:
                return resp.json().get("messages", [])
        except Exception:
            pass
        return []
    
    def message_exists(
        self,
        channel_name: str,
        message: str,
        username: Optional[str] = None,
        contains: bool = False
    ) -> bool:
        """
        Check if a message exists in a channel.
        
        Args:
            channel_name: Name of the channel
            message: Message text to find
            username: Optional username to filter by
            contains: If True, check if message contains text rather than exact match
        """
        messages = self.get_channel_messages(channel_name)
        
        for msg in messages:
            msg_text = msg.get("msg", "")
            msg_user = msg.get("u", {}).get("username", "")
            
            # Check username filter
            if username and msg_user != username:
                continue
            
            # Check message content
            if contains:
                if message in msg_text:
                    return True
            else:
                if msg_text == message:
                    return True
        
        return False
    
    def message_contains_all(
        self,
        channel_name: str,
        required_strings: List[str],
        username: Optional[str] = None
    ) -> bool:
        """Check if any message in channel contains all required strings."""
        messages = self.get_channel_messages(channel_name)
        
        for msg in messages:
            msg_text = msg.get("msg", "")
            msg_user = msg.get("u", {}).get("username", "")
            
            if username and msg_user != username:
                continue
            
            if all(s in msg_text for s in required_strings):
                return True
        
        return False
    
    def get_message_content(
        self,
        channel_name: str,
        username: Optional[str] = None
    ) -> Optional[str]:
        """Get the most recent message content from a channel."""
        messages = self.get_channel_messages(channel_name)
        
        for msg in messages:
            msg_user = msg.get("u", {}).get("username", "")
            
            if username and msg_user != username:
                continue
            
            return msg.get("msg", "")
        
        return None
    
    def get_dm_messages(self, username: str, count: int = 50) -> List[Dict]:
        """Get direct messages with a user."""
        try:
            # Create or get DM room
            resp = requests.post(
                f"{self.url}/api/v1/im.create",
                json={"username": username},
                headers=self._get_headers(),
                timeout=10
            )
            
            if resp.status_code != 200:
                return []
            
            room_id = resp.json().get("room", {}).get("_id")
            if not room_id:
                return []
            
            # Get message history
            resp = requests.get(
                f"{self.url}/api/v1/im.history",
                params={"roomId": room_id, "count": count},
                headers=self._get_headers(),
                timeout=10
            )
            
            if resp.status_code == 200:
                return resp.json().get("messages", [])
        except Exception:
            pass
        return []
    
    def dm_contains(self, username: str, message: str, contains: bool = True) -> bool:
        """Check if DM with user contains a message."""
        messages = self.get_dm_messages(username)
        
        for msg in messages:
            msg_text = msg.get("msg", "")
            if contains:
                if message in msg_text:
                    return True
            else:
                if msg_text == message:
                    return True
        
        return False
    
    def get_channel_owner(self, channel_name: str) -> Optional[str]:
        """Get the owner of a channel."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/channels.info",
                params={"roomName": channel_name},
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("success"):
                    return data["channel"].get("u", {}).get("username")
        except Exception:
            pass
        return None
    
    def user_is_moderator(self, channel_name: str, username: str) -> bool:
        """Check if a user is a moderator of a channel."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/channels.moderators",
                params={"roomName": channel_name},
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                data = resp.json()
                moderators = data.get("moderators", [])
                return any(m.get("username") == username for m in moderators)
        except Exception:
            pass
        return False
    
    def user_has_global_role(self, username: str, role: str) -> bool:
        """
        Check if a user has a global role (e.g., 'moderator', 'owner', 'leader').
        Uses roles.getUsersInRole API endpoint.
        """
        try:
            resp = requests.get(
                f"{self.url}/api/v1/roles.getUsersInRole",
                params={"role": role},
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                data = resp.json()
                users = data.get("users", [])
                return any(u.get("username") == username for u in users)
        except Exception:
            pass
        return False


# =============================================================================
# Plane Verifier
# =============================================================================

class PlaneVerifier:
    """
    Verify Plane state for checkpoint evaluation.
    
    Provides methods to check:
    - Project existence
    - Issue existence and content
    - Issue assignments
    - Project members
    """
    
    def __init__(
        self,
        url: str = PLANE_URL,
        workspace: str = PLANE_WORKSPACE
    ):
        self.url = url.rstrip("/")
        self.workspace = workspace
        self.api_key = os.environ.get("PLANE_API_KEY", "")
    
    def _get_headers(self) -> Dict[str, str]:
        """Get API headers."""
        return {
            "Content-Type": "application/json",
            "X-API-Key": self.api_key
        }
    
    def get_projects(self) -> List[Dict]:
        """Get all projects in the workspace."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/workspaces/{self.workspace}/projects/",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json().get("results", resp.json() if isinstance(resp.json(), list) else [])
        except Exception:
            pass
        return []
    
    def project_exists(self, project_name: str) -> bool:
        """Check if a project exists by name."""
        projects = self.get_projects()
        return any(
            p.get("name", "").lower() == project_name.lower()
            for p in projects
        )
    
    def get_project_id(self, project_name: str) -> Optional[str]:
        """Get project ID by name."""
        projects = self.get_projects()
        for p in projects:
            if p.get("name", "").lower() == project_name.lower():
                return p.get("id")
        return None
    
    def get_project_issues(self, project_id: str) -> List[Dict]:
        """Get all issues in a project."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/workspaces/{self.workspace}/projects/{project_id}/issues/",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json().get("results", resp.json() if isinstance(resp.json(), list) else [])
        except Exception:
            pass
        return []
    
    def issue_exists(self, project_id: str, title: str) -> bool:
        """Check if an issue exists in a project."""
        issues = self.get_project_issues(project_id)
        return any(
            i.get("name", "").lower() == title.lower()
            for i in issues
        )
    
    def issue_assigned_to(self, project_id: str, title: str, assignee_id: str) -> bool:
        """Check if an issue is assigned to a specific user."""
        issues = self.get_project_issues(project_id)
        for issue in issues:
            if issue.get("name", "").lower() == title.lower():
                assignees = issue.get("assignees", [])
                return assignee_id in assignees
        return False
    
    def get_project_members(self, project_id: str) -> List[Dict]:
        """Get all members of a project."""
        try:
            resp = requests.get(
                f"{self.url}/api/v1/workspaces/{self.workspace}/projects/{project_id}/members/",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json().get("results", resp.json() if isinstance(resp.json(), list) else [])
        except Exception:
            pass
        return []


# =============================================================================
# GitLab Verifier
# =============================================================================

class GitLabVerifier:
    """
    Verify GitLab state for checkpoint evaluation.
    
    Provides methods to check:
    - Project existence
    - Issue existence
    - Wiki pages
    - File existence
    - Milestones
    """
    
    def __init__(
        self,
        url: str = GITLAB_URL,
        token: str = ""
    ):
        self.url = url.rstrip("/")
        self.token = token or GITLAB_TOKEN or os.environ.get("GITLAB_TOKEN", "")
    
    def _get_headers(self) -> Dict[str, str]:
        """Get API headers."""
        return {
            "Private-Token": self.token
        }
    
    def get_projects(self) -> List[Dict]:
        """Get all accessible projects."""
        try:
            resp = requests.get(
                f"{self.url}/api/v4/projects",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return []
    
    def project_exists(self, project_path: str) -> bool:
        """Check if a project exists by path (e.g., 'group/project')."""
        try:
            # URL encode the path
            encoded_path = project_path.replace("/", "%2F")
            resp = requests.get(
                f"{self.url}/api/v4/projects/{encoded_path}",
                headers=self._get_headers(),
                timeout=10
            )
            return resp.status_code == 200
        except Exception:
            return False
    
    def get_project_id(self, project_path: str) -> Optional[int]:
        """Get project ID by path."""
        try:
            encoded_path = project_path.replace("/", "%2F")
            resp = requests.get(
                f"{self.url}/api/v4/projects/{encoded_path}",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json().get("id")
        except Exception:
            pass
        return None
    
    def get_project_issues(self, project_id: int) -> List[Dict]:
        """Get all issues in a project."""
        try:
            resp = requests.get(
                f"{self.url}/api/v4/projects/{project_id}/issues",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return []
    
    def issue_exists(self, project_id: int, title: str) -> bool:
        """Check if an issue exists in a project."""
        issues = self.get_project_issues(project_id)
        return any(
            i.get("title", "").lower() == title.lower()
            for i in issues
        )
    
    def get_wiki_pages(self, project_id: int) -> List[Dict]:
        """Get all wiki pages in a project."""
        try:
            resp = requests.get(
                f"{self.url}/api/v4/projects/{project_id}/wikis",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return []
    
    def wiki_page_exists(self, project_id: int, slug: str) -> bool:
        """Check if a wiki page exists."""
        try:
            resp = requests.get(
                f"{self.url}/api/v4/projects/{project_id}/wikis/{slug}",
                headers=self._get_headers(),
                timeout=10
            )
            return resp.status_code == 200
        except Exception:
            return False
    
    def file_exists(self, project_id: int, file_path: str, ref: str = "main") -> bool:
        """Check if a file exists in the repository."""
        try:
            encoded_path = file_path.replace("/", "%2F")
            resp = requests.get(
                f"{self.url}/api/v4/projects/{project_id}/repository/files/{encoded_path}",
                params={"ref": ref},
                headers=self._get_headers(),
                timeout=10
            )
            return resp.status_code == 200
        except Exception:
            return False
    
    def get_file_content(self, project_id: int, file_path: str, ref: str = "main") -> Optional[str]:
        """Get file content from repository."""
        try:
            encoded_path = file_path.replace("/", "%2F")
            resp = requests.get(
                f"{self.url}/api/v4/projects/{project_id}/repository/files/{encoded_path}/raw",
                params={"ref": ref},
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.text
        except Exception:
            pass
        return None
    
    def get_milestones(self, project_id: int) -> List[Dict]:
        """Get all milestones in a project."""
        try:
            resp = requests.get(
                f"{self.url}/api/v4/projects/{project_id}/milestones",
                headers=self._get_headers(),
                timeout=10
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return []
    
    def milestone_exists(self, project_id: int, title: str) -> bool:
        """Check if a milestone exists."""
        milestones = self.get_milestones(project_id)
        return any(
            m.get("title", "").lower() == title.lower()
            for m in milestones
        )


# =============================================================================
# ownCloud Verifier
# =============================================================================

class OwnCloudVerifier:
    """
    Verify ownCloud state for checkpoint evaluation.
    
    Provides methods to check:
    - File existence
    - File content
    - Directory listing
    """
    
    def __init__(
        self,
        url: str = OWNCLOUD_URL,
        user: str = OWNCLOUD_USER,
        password: str = OWNCLOUD_PASSWORD
    ):
        self.url = url.rstrip("/")
        self.user = user
        self.password = password
        self.auth = (user, password)
    
    def _webdav_url(self, path: str = "") -> str:
        """Get WebDAV URL for a path."""
        path = path.lstrip("/")
        return f"{self.url}/remote.php/dav/files/{self.user}/{path}"
    
    def file_exists(self, path: str) -> bool:
        """Check if a file exists."""
        try:
            resp = requests.head(
                self._webdav_url(path),
                auth=self.auth,
                timeout=10
            )
            return resp.status_code == 200
        except Exception:
            return False
    
    def get_file_content(self, path: str) -> Optional[str]:
        """Get file content."""
        try:
            resp = requests.get(
                self._webdav_url(path),
                auth=self.auth,
                timeout=10
            )
            if resp.status_code == 200:
                return resp.text
        except Exception:
            pass
        return None
    
    def list_directory(self, path: str = "") -> List[str]:
        """List files in a directory using PROPFIND."""
        try:
            resp = requests.request(
                "PROPFIND",
                self._webdav_url(path),
                auth=self.auth,
                headers={"Depth": "1"},
                timeout=10
            )
            if resp.status_code in [200, 207]:
                # Parse WebDAV XML response
                # Simple extraction of hrefs
                import re
                hrefs = re.findall(r'<d:href>([^<]+)</d:href>', resp.text)
                return [h.split("/")[-1] for h in hrefs if h]
        except Exception:
            pass
        return []
    
    def file_contains(self, path: str, text: str) -> bool:
        """Check if a file contains specific text."""
        content = self.get_file_content(path)
        if content:
            return text in content
        return False
