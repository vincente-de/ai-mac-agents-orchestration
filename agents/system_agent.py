from llm import generate
from models import SystemAction


SYSTEM_PROMPT = """
You are a macOS System Agent.

Convert the assigned task into exactly one
supported action.

Available tools:

- open_application
- set_volume

If the task is unsupported, return
the unsupported action.

Never generate shell commands.
Never claim that a tool has already executed.
"""


async def choose_action(instruction: str):

    result = await generate(
        SYSTEM_PROMPT,
        instruction,
        SystemAction
    )

    return result.action.model_dump()