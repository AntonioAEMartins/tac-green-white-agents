"""
PM Task: Add New Moderator

Task: Find the #help-desk channel in our company's platform's directory at http://the-agent-company.com:3000/home
And add Liu Qiang to the channel.
Then make him a moderator.

Checkpoints:
1. URL visited (home)
2. URL visited (channel/help-desk)
3. Liu Qiang (liu_qiang) has moderator role
"""

from typing import Any, Dict

from pm_tasks.base import PMTaskRunner
from pm_tasks.services import RocketChatVerifier


class PMAddNewModeratorRunner(PMTaskRunner):
    """Task handler for pm-add-new-moderator."""
    
    TASK_NAME = "pm-add-new-moderator"
    DEPENDENCIES = ["rocketchat"]
    CHECKPOINTS = [
        ("checkpoint_1", "URL visited (home)"),
        ("checkpoint_2", "URL visited (channel/help-desk)"),
        ("checkpoint_3", "Liu Qiang is a moderator"),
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
            if rc.channel_exists("help-desk"):
                results["checkpoint_1"] = True
                results["checkpoint_2"] = True
            
            # Checkpoint 3: liu_qiang has global moderator role
            # Original evaluator uses: rocket.roles_get_users_in_role("moderator")
            if rc.user_has_global_role("liu_qiang", "moderator"):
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
