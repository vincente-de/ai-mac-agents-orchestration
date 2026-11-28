import os
import json

from ollama import AsyncClient

MODEL = os.getenv("VINCENTE_MODEL", "qwen2.5:7b")

client = AsyncClient(
    host="http://127.0.0.1:11434",
    timeout=120
)


async def generate(system_prompt, user_prompt, schema):

    json_schema = schema.model_json_schema()

    response = await client.chat(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    system_prompt
                    + "\nReturn JSON matching this schema:\n"
                    + json.dumps(json_schema)
                )
            },
            {
                "role": "user",
                "content": user_prompt
            }
        ],
        format=json_schema,
        options={"temperature": 0}
    )

    return schema.model_validate_json(
        response.message.content
    )