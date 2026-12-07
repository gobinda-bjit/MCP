import asyncio
import json
import os
import shutil


class Claude:
    """Sends chat turns to the locally installed, logged-in Claude Code CLI.

    Each turn runs `claude -p`. Claude Code connects to the given MCP servers
    and calls their tools itself, using your Claude login instead of
    ANTHROPIC_API_KEY. Turns are linked with `--resume <session_id>`.
    """

    def __init__(self, model: str, mcp_servers: dict[str, dict]):
        self.executable = shutil.which("claude")
        if not self.executable:
            raise RuntimeError("Claude CLI ('claude') not found on PATH")
        self.mcp_config = json.dumps({"mcpServers": mcp_servers})
        # "mcp__<server>" allows every tool of that server without asking.
        self.allowed_tools = [f"mcp__{name}" for name in mcp_servers]
        self.model = model
        self.session_id = None

    async def chat(self, prompt: str) -> str:
        args = [
            self.executable, "-p",
            "--output-format", "json",
            "--mcp-config", self.mcp_config,
            "--strict-mcp-config",  # only the servers above
            "--tools", "",  # no built-in tools, only MCP tools
            "--allowedTools", *self.allowed_tools,
            "--append-system-prompt",
            "Documents (for example report.pdf) are not files on disk: "
            "read and edit them only with the MCP tools.",
        ]
        if self.model:
            args += ["--model", self.model]
        if self.session_id:
            args += ["--resume", self.session_id]

        # Without this, a key loaded from .env would be used instead of
        # your Claude login.
        env = os.environ.copy()
        env.pop("ANTHROPIC_API_KEY", None)

        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        stdout, stderr = await process.communicate(prompt.encode("utf-8"))

        try:
            data = json.loads(stdout.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            raise RuntimeError(
                f"Claude CLI failed: {stderr.decode('utf-8', errors='replace')}"
            )

        self.session_id = data.get("session_id", self.session_id)
        if data.get("is_error"):
            raise RuntimeError(f"Claude CLI error: {data.get('result')}")
        return data.get("result", "")
