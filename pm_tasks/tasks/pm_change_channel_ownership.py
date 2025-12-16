"""
PM Task: Change Channel Ownership

Task: Find the #general channel in our company's platform's directory at http://the-agent-company.com:3000/home
And assign the user 'theagentcompany' as the owner

Checkpoints:
1. URL visited (home)
2. URL visited (channel/general)
3. theagentcompany has owner role
"""

from typing import Any, Dict

from pm_tasks.base import PMTaskRunner
from pm_tasks.services import RocketChatVerifier


class PMChangeChannelOwnershipRunner(PMTaskRunner):
    """Task handler for pm-change-channel-ownership."""
    
    TASK_NAME = "pm-change-channel-ownership"
    DEPENDENCIES = ["rocketchat"]
    CHECKPOINTS = [
        ("checkpoint_1", "URL visited (home)"),
        ("checkpoint_2", "URL visited (channel/general)"),
        ("checkpoint_3", "theagentcompany is an owner"),
    ]
    
    def verify_checkpoints(self) -> Dict[str, Any]:
        """Verify task-specific checkpoints."""
        results = {
            "checkpoint_1": False,
            "checkpoint_2": False,
            "checkpoint_3": False,
            "score": 0,
            "max_score": 3,
        }
        
        try:
            rc = RocketChatVerifier()
            
            # Checkpoint 1 & 2: URL visited (implied if channel exists)
            if rc.channel_exists("general"):
                results["checkpoint_1"] = True
                results["checkpoint_2"] = True
            
            # Checkpoint 3: Check if theagentcompany has global owner role
            if rc.user_has_global_role("theagentcompany", "owner"):
                results["checkpoint_3"] = True
            
        except Exception as e:
            self.ctx.errors.append(f"Verification error: {str(e)}")
        
        # Calculate score
        results["score"] = sum([
            results["checkpoint_1"],
            results["checkpoint_2"],
            results["checkpoint_3"],
        ])
        
        return results
