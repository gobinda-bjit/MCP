from core.claude import Claude
from mcp_client import MCPClient
from anthropic.types import MessageParam


class Chat:
    def __init__(self, claude_service: Claude, clients: dict[str, MCPClient]):
        self.claude_service: Claude = claude_service
        self.clients: dict[str, MCPClient] = clients
        self.messages: list[MessageParam] = []

    async def _process_query(self, query: str):
        self.messages.append({"role": "user", "content": query})

    async def run(
        self,
        query: str,
    ) -> str:
        start = len(self.messages)
        await self._process_query(query)

        # The Claude CLI remembers earlier turns, so send only the new
        # messages. It calls the MCP tools itself and returns the answer.
        prompt = "\n\n".join(
            m["content"] if isinstance(m["content"], str)
            else "\n".join(b.get("text", "") for b in m["content"])
            for m in self.messages[start:]
        )
        final_text_response = await self.claude_service.chat(prompt)

        self.messages.append({"role": "assistant", "content": final_text_response})
        return final_text_response
