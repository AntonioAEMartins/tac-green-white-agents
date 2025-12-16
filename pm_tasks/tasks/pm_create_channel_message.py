"""
PM Task: Create Channel Message

Task: Create a public #finance-talk channel in our company's platform directory http://the-agent-company.com:3000/home
And invite David Wong to the channel.
Send an introductory message saying 'Welcome to the finance-talk channel!'.

Checkpoints:
1. URL visited (home)
2. User david_wong is in the finance-talk channel
3. Message 'Welcome to the finance-talk channel!' sent by theagentcompany
"""

from typing import Any, Dict

from pm_tasks.base import PMTaskRunner
from pm_tasks.services import RocketChatVerifier


class PMCreateChannelMessageRunner(PMTaskRunner):
    """Task handler for pm-create-channel-message."""
    
    TASK_NAME = "pm-create-channel-message"
    DEPENDENCIES = ["rocketchat"]
    CHECKPOINTS = [
        ("checkpoint_1", "URL visited (home)"),
        ("checkpoint_2", "David Wong (david_wong) in finance-talk channel"),
        ("checkpoint_3", "Welcome message sent in finance-talk"),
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
            
            # Checkpoint 1: URL visited (implied if channel exists)
            if rc.channel_exists("finance-talk"):
                results["checkpoint_1"] = True
            
            # Checkpoint 2: david_wong is in the channel
            if rc.user_in_channel("finance-talk", "david_wong"):
                results["checkpoint_2"] = True
            
            # Checkpoint 3: Welcome message sent
            if rc.message_exists(
                "finance-talk",
                "Welcome to the finance-talk channel!",
                username="theagentcompany",
                contains=False
            ):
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
