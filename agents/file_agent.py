from llm import generate
from models import FileAction


SYSTEM_PROMPT = """
You are a File Management Agent.

Your only supported operation is listing
the contents of the Vincente workspace.

Use list_workspace for that operation.

Return unsupported for other requests.

Never read, modify or delete files.
"""


async def choose_action(instruction: str):

    result = await generate(
        SYSTEM_PROMPT,
        instruction,
        FileAction
    )

    return result.model_dump()