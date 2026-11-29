import logging
from state import AgentState
from config import AgentConfig
from action_verifier import ActionVerifier

logger = logging.getLogger(__name__)


def build_verifier_node(cfg: AgentConfig):

    action_verifier = ActionVerifier()

    def verifier_node(state: AgentState) -> dict:

        logger.info(
            "node=verifier step=%d",
            state.get("step", 0)
        )

        old_screenshot = state.get("old_resized_screenshot")
        new_screenshot = state.get("resized_screenshot")
        elements = state.get("elements")
        last_action = state.get("last_action")

        result = action_verifier.verify(
            old_screenshot=old_screenshot,
            new_screenshot=new_screenshot,
            elements=elements,
            last_action=last_action,
        )

        local_diff = result["local"]
        global_diff = result["global"]

        logger.info(
            "verification result | local=%s global=%s",
            local_diff,
            global_diff,
        )

        return {
            "local_diff": local_diff,
            "global_diff": global_diff,
        }

    return verifier_node