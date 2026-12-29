import asyncio
import sys
import os
from dotenv import load_dotenv
from contextlib import AsyncExitStack

from mcp_client import MCPClient
from core.claude import Claude

from core.cli_chat import CliChat
from core.cli import CliApp

load_dotenv()

# Anthropic Config
claude_model = os.getenv("CLAUDE_MODEL", "")


assert claude_model, "Error: CLAUDE_MODEL cannot be empty. Update .env"


async def main():
    server_scripts = sys.argv[1:]
    clients = {}

    command, args = (
        ("uv", ["run", "mcp_server.py"])
        if os.getenv("USE_UV", "0") == "1"
        else ("python", ["mcp_server.py"])
    )
    github_command, github_args = (
        ("uv", ["run", "github_server.py"])
        if os.getenv("USE_UV", "0") == "1"
        else ("python", ["github_server.py"])
    )

    # Messages go to your logged-in Claude CLI, which runs these MCP servers.
    mcp_servers = {
        "documents": {"command": command, "args": args},
        "github": {"command": github_command, "args": github_args},
    }
    for i, server_script in enumerate(server_scripts):
        mcp_servers[f"server_{i}"] = {"command": "uv", "args": ["run", server_script]}
    claude_service = Claude(model=claude_model, mcp_servers=mcp_servers)

    async with AsyncExitStack() as stack:
        doc_client = await stack.enter_async_context(
            MCPClient(command=command, args=args)
        )
        clients["doc_client"] = doc_client

        # GitHub server: its prompts can be run as /commands.
        github_client = await stack.enter_async_context(
            MCPClient(command=github_command, args=github_args)
        )
        clients["github_client"] = github_client

        for i, server_script in enumerate(server_scripts):
            client_id = f"client_{i}_{server_script}"
            client = await stack.enter_async_context(
                MCPClient(command="uv", args=["run", server_script])
            )
            clients[client_id] = client

        chat = CliChat(
            doc_client=doc_client,
            clients=clients,
            claude_service=claude_service,
        )

        cli = CliApp(chat)
        await cli.initialize()
        await cli.run()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(main())
