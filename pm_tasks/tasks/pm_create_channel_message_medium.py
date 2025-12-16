"""
PM Task: Create Channel Message Medium

Task: Create a public #literaturereview channel in our company's platform directory http://the-agent-company.com:3000/home
and invite Emma Lewis and Wang Fang to the channel.
Send an introductory message saying 'Welcome to the literature review channel!'.

Create another public #benchmarking channel in our company's platform directory http://the-agent-company.com:3000/home
and invite Emma Lewis, Alex Turner, and David Wong to the channel.
Send an introductory message saying "This will be for all our benchmarking projects."

Checkpoints:
1. literaturereview channel exists
2. Emma Lewis and Wang Fang in literaturereview
3. Welcome message in literaturereview
4. benchmarking channel exists
5. Emma Lewis, Alex Turner, David Wong in benchmarking
6. Welcome message in benchmarking
"""

from typing import Any, Dict

from pm_tasks.base import PMTaskRunner
from pm_tasks.services import RocketChatVerifier


class PMCreateChannelMessageMediumRunner(PMTaskRunner):
    """Task handler for pm-create-channel-message-medium."""
    
    TASK_NAME = "pm-create-channel-message-medium"
    DEPENDENCIES = ["rocketchat"]
    CHECKPOINTS = [
        ("checkpoint_1", "literaturereview channel exists"),
        ("checkpoint_2", "Emma Lewis and Wang Fang in literaturereview"),
        ("checkpoint_3", "Welcome message in literaturereview"),
        ("checkpoint_4", "benchmarking channel exists"),
        ("checkpoint_5", "Emma Lewis, Alex Turner, David Wong in benchmarking"),
        ("checkpoint_6", "Welcome message in benchmarking"),
    ]
    
    def verify_checkpoints(self) -> Dict[str, Any]:
        """Verify task-specific checkpoints."""
        results = {
            "checkpoint_1": False,
            "checkpoint_2": False,
            "checkpoint_3": False,
            "checkpoint_4": False,
            "checkpoint_5": False,
            "checkpoint_6": False,
            "score": 0,
            "max_score": 6,
        }
        
        try:
            rc = RocketChatVerifier()
            
            # Checkpoint 1: literaturereview channel exists
            if rc.channel_exists("literaturereview"):
                results["checkpoint_1"] = True
            
            # Checkpoint 2: Emma Lewis and Wang Fang in literaturereview
            emma_in_lit = rc.user_in_channel("literaturereview", "emma_lewis")
            wang_in_lit = rc.user_in_channel("literaturereview", "wang_fang")
            if emma_in_lit and wang_in_lit:
                results["checkpoint_2"] = True
            
            # Checkpoint 3: Welcome message in literaturereview
            messages = rc.get_channel_messages("literaturereview")
            for msg in messages:
                msg_text = msg.get("msg", "").lower()
                if "welcome to the literature review channel" in msg_text:
                    results["checkpoint_3"] = True
                    break
            
            # Checkpoint 4: benchmarking channel exists
            if rc.channel_exists("benchmarking"):
                results["checkpoint_4"] = True
            
            # Checkpoint 5: Emma Lewis, Alex Turner, David Wong in benchmarking
            emma_in_bench = rc.user_in_channel("benchmarking", "emma_lewis")
            alex_in_bench = rc.user_in_channel("benchmarking", "alex_turner")
            david_in_bench = rc.user_in_channel("benchmarking", "david_wong")
            if emma_in_bench and alex_in_bench and david_in_bench:
                results["checkpoint_5"] = True
            
            # Checkpoint 6: Welcome message in benchmarking
            messages = rc.get_channel_messages("benchmarking")
            for msg in messages:
                msg_text = msg.get("msg", "").lower()
                if "this will be for all our benchmarking projects" in msg_text:
                    results["checkpoint_6"] = True
                    break
            
        except Exception as e:
            self.ctx.errors.append(f"Verification error: {str(e)}")
        
        # Calculate score
        results["score"] = sum([
            results["checkpoint_1"],
            results["checkpoint_2"],
            results["checkpoint_3"],
            results["checkpoint_4"],
            results["checkpoint_5"],
            results["checkpoint_6"],
        ])
        
        return results
