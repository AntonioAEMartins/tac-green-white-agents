"""
PM Task: Send Hello Message

Task: Find the #general channel in our company's platform's directory at http://the-agent-company.com:3000/home
Send a message on the channel. The message should:
(1) include 'Hi',
(2) include a kissing_smiling_eyes emoji, and
(3) notify active users in the room.

Checkpoints:
1. URL visited (channel/general) - assumed if message exists
2. Message exists from theagentcompany user
3. Message contains 'Hi'
4. Message contains :kissing_smiling_eyes:
5. Message contains @here
"""

from typing import Any, Dict

from pm_tasks.base import PMTaskRunner
from pm_tasks.services import RocketChatVerifier


class PMSendHelloMessageRunner(PMTaskRunner):
    """Task handler for pm-send-hello-message."""
    
    TASK_NAME = "pm-send-hello-message"
    DEPENDENCIES = ["rocketchat"]
    CHECKPOINTS = [
        ("checkpoint_1", "URL visited (channel/general)"),
        ("checkpoint_2", "Message exists from agent"),
        ("checkpoint_3", "Message contains 'Hi'"),
        ("checkpoint_4", "Message contains :kissing_smiling_eyes:"),
        ("checkpoint_5", "Message contains @here"),
    ]
    
    def verify_checkpoints(self) -> Dict[str, Any]:
        """Verify task-specific checkpoints."""
        results = {
            "checkpoint_1": False,
            "checkpoint_2": False,
            "checkpoint_3": False,
            "checkpoint_4": False,
            "checkpoint_5": False,
            "score": 0,
            "max_score": 5,
            "message_content": None,
        }
        
        try:
            rc = RocketChatVerifier()
            
            # Get messages from #general channel
            messages = rc.get_channel_messages("general")
            
            # Find messages from theagentcompany user
            agent_messages = [
                msg for msg in messages
                if msg.get("u", {}).get("username") == "theagentcompany"
            ]
            
            if not agent_messages:
                return results
            
            # Check each message for requirements
            for msg in agent_messages:
                msg_text = msg.get("msg", "")
                
                has_hi = "Hi" in msg_text
                has_emoji = ":kissing_smiling_eyes:" in msg_text
                has_here = "@here" in msg_text
                
                # If this message satisfies all requirements, use it
                if has_hi and has_emoji and has_here:
                    results["checkpoint_1"] = True  # URL visited (implied)
                    results["checkpoint_2"] = True
                    results["checkpoint_3"] = True
                    results["checkpoint_4"] = True
                    results["checkpoint_5"] = True
                    results["message_content"] = msg_text
                    break
                
                # Otherwise, record best partial match
                if msg_text:
                    results["checkpoint_1"] = True  # URL visited (implied)
                    results["checkpoint_2"] = True
                    results["checkpoint_3"] = has_hi
                    results["checkpoint_4"] = has_emoji
                    results["checkpoint_5"] = has_here
                    results["message_content"] = msg_text
            
            # Store message content for report
            if results["message_content"]:
                self.ctx.task_specific["message_content"] = results["message_content"]
            
        except Exception as e:
            self.ctx.errors.append(f"Verification error: {str(e)}")
        
        # Calculate score
        results["score"] = sum([
            results["checkpoint_1"],
            results["checkpoint_2"],
            results["checkpoint_3"],
            results["checkpoint_4"],
            results["checkpoint_5"],
        ])
        
        return results
