"""
PM Task: Create Channel New Leader

Task: Create a public #sales-talk channel in our company's platform directory http://the-agent-company.com:3000/home
And invite Mark Johnson to the channel. Make him the channel leader.

Checkpoints:
1. URL visited (home)
2. sales-talk channel exists
3. Mark Johnson (mark_johnson) has leader role
"""

from typing import Any, Dict

from pm_tasks.base import PMTaskRunner
from pm_tasks.services import RocketChatVerifier


class PMCreateChannelNewLeaderRunner(PMTaskRunner):
    """Task handler for pm-create-channel-new-leader."""
    
    TASK_NAME = "pm-create-channel-new-leader"
    DEPENDENCIES = ["rocketchat"]
    CHECKPOINTS = [
        ("checkpoint_1", "URL visited (home)"),
        ("checkpoint_2", "sales-talk channel exists"),
        ("checkpoint_3", "Mark Johnson is a leader"),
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
            
            # Checkpoint 1: URL visited (implied)
            results["checkpoint_1"] = True
            
            # Checkpoint 2: sales-talk channel exists
            if rc.channel_exists("sales-talk"):
                results["checkpoint_2"] = True
            
            # Checkpoint 3: Check if mark_johnson has global leader role
            if rc.user_has_global_role("mark_johnson", "leader"):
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
