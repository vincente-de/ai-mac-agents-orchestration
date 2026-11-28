import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from orchestration.engine import build_graph


async def main():

    server_path = (
        Path(__file__).resolve().parent
        / "mcp_servers"
        / "mac_server.py"
    )

    server = StdioServerParameters(
        command=sys.executable,
        args=[str(server_path)]
    )

    async with stdio_client(server) as (read, write):

        async with ClientSession(read, write) as session:

            await session.initialize()

            tools = await session.list_tools()

            print("Vincente AI is ready")
            print(
                "Available MCP tools:",
                [tool.name for tool in tools.tools]
            )

            app = build_graph(session)

            while True:

                request = await asyncio.to_thread(
                    input, "\nYou: "
                )

                if request.lower().strip() == "exit":
                    break

                if not request.strip():
                    continue

                try:
                    result = await app.ainvoke(
                        {
                            "request": request,
                            "tasks": [],
                            "index": 0,
                            "results": [],
                            "error": "",
                            "message": ""
                        },
                        config={"recursion_limit": 20}
                    )

                    for item in result["results"]:
                        print("Vincente:", item)

                    if result["error"]:
                        print(
                            "Execution stopped:",
                            result["error"]
                        )

                    elif not result["tasks"]:
                        print("Vincente:", result["message"])

                except Exception as exc:
                    print("Request failed:", exc)


if __name__ == "__main__":
    asyncio.run(main())