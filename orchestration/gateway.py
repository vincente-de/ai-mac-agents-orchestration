
import os
import asyncio
import logging

from datetime import timedelta
from mcp.types import TextContent


logging.basicConfig(
    filename="vincente-audit.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


# Agent-level tool permissions
PERMISSIONS = {
    "system": {
        "open_application",
        "set_volume"
    },
    "file": {
        "list_workspace"
    }
}


async def execute(session, agent, action, request):

    tool = action["tool"]

    # 1. Permission hook
    if tool not in PERMISSIONS.get(agent, set()):

        logging.warning(
            "PERMISSION_DENIED %s %s", agent, tool
        )

        raise PermissionError(
            f"{agent} cannot execute {tool}"
        )

    # 2. Extract tool arguments
    arguments = {
        key: value
        for key, value in action.items()
        if key != "tool"
    }

    # 3. Display execution details
    print("\n------------------------------")
    print(f"Original request: {request}")
    print(f"Agent: {agent}")
    print(f"Tool: {tool}")
    print(f"Arguments: {arguments}")
    print("------------------------------")

    # 4. Human approval hook
    if os.getenv("VINCENTE_VOICE") == "1":

        from voice import speak, listen

        argument_text = ", ".join(
            f"{key.replace('_', ' ')} {value}"
            for key, value in arguments.items()
        )

        await asyncio.to_thread(
            speak,
            f"Requested action: "
            f"{tool.replace('_', ' ')}. "
            f"{argument_text}. "
            f"Say approve action to continue."
        )

        answer = await asyncio.to_thread(
            listen, 8, 5
        )

        print(f"Voice approval response: {answer}")

        approval = (
            "y"
            if answer.lower().strip(" .!?")
            == "approve action"
            else "n"
        )

    else:

        # Keyboard approval
        approval = await asyncio.to_thread(
            input,
            "Approve this action? (y/n): "
        )

    # 5. Validate approval
    if approval.strip().lower() != "y":

        logging.info(
            "DENIED %s %s", agent, tool
        )

        raise PermissionError(
            "User denied action or approval timed out"
        )

    # 6. Record execution start
    logging.info(
        "STARTED %s %s", agent, tool
    )

    # 7. Execute MCP tool
    try:

        result = await session.call_tool(
            tool,
            arguments=arguments,
            read_timeout_seconds=timedelta(
                seconds=20
            )
        )

        # 8. Post-tool-use validation
        if result.isError:
            raise RuntimeError(
                f"MCP tool failed: {tool}"
            )

    except Exception:

        logging.exception(
            "FAILED %s %s", agent, tool
        )

        raise

    # 9. Audit successful execution
    logging.info(
        "COMPLETED %s %s", agent, tool
    )

    # 10. Return tool response
    return [
        item.text
        for item in result.content
        if isinstance(item, TextContent)
    ]
