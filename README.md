# MCP

## 1. Prerequisites

Install these tools first:

| Tool | Version | Needed for | Install |
|------|---------|-----------|---------|
| Python | 3.10 – 3.13 | Running the server and client | https://www.python.org/downloads/ |
| uv | latest | Managing the virtual environment and running scripts (recommended) | `pip install uv` |
| Node.js | 18+ | Only for the MCP Inspector (testing the server in a browser) | https://nodejs.org/ |
| Claude Code CLI (`claude`) | latest | The chat app (`main.py`): it sends your messages to Claude with your Claude login | https://docs.claude.com/en/docs/claude-code |


Check what is installed:

```bash
python --version
uv --version
node --version
claude --version
```

## 2. Install the dependencies

```bash
cd cli_project
```

### If uv is not installed
```bash
python -m pip install --user uv
```


### If .venv is not generated
```bash
python -m uv sync --python 3.13
```

## 3. Log in to the Claude CLI and configure `.env`

The chat app does not use an Anthropic API key. It runs your installed `claude` CLI, which uses the login you saved there.

1. Log in once. Run `claude` and follow the browser login (or type `/login` inside it).
2. Check the login:

   ```bash
   claude auth status
   ```

   It should show `"loggedIn": true`.

3. Create `cli_project/.env`:

   ```env
   # Required: the model the Claude CLI uses. Your account must have access to it.
   CLAUDE_MODEL="claude-haiku-4-5"

   # 1 = start mcp_server.py with "uv run", 0 = start it with "python"
   USE_UV=1
   ```

`ANTHROPIC_API_KEY` is no longer needed. If `.env` still contains it, the app removes it before starting `claude`, so usage always goes through your Claude login.

# 4 Run and Test `mcp_server.py`

The Inspector is a web page where you can list and call the server's tools. It requires Node.js.

```bash
uv run mcp dev mcp_server.py
```

To test the Python client instead, run:

```bash
uv run mcp_client.py
```

It starts the server, lists its tools and prints them (`read_doc_content` and `edit_document`).

## 5. Tools in `mcp_server.py`

The server (`FastMCP("DocumentMCP")`) provides two tools:

| Tool | Python function | Description |
|------|-----------------|-------------|
| `read_doc_content` | `read_document` | Read the content of a document and return it as a string. |
| `edit_document` | `edit_document` | Edit a document by replacing a string in the document content with a new string. |

### 5.1 `read_doc_content`

Reads one document and returns its text.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `doc_id` | string | Yes | Id of the document to read (for example `report.pdf`) |

- **Returns:** the document content as a string.
- **Error:** `Doc with id <doc_id> not found` if `doc_id` does not exist.

Example input:

```json
{ "doc_id": "report.pdf" }
```

Result:

```
The report details the state of a 20m condenser tower.
```

### 5.2 `edit_document`

Replaces text in a document with new text.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `doc_id` | string | Yes | Id of the document that will be edited |
| `old_str` | string | Yes | The text to replace. Must match exactly, including whitespace. |
| `new_str` | string | Yes | The new text to insert in place of the old text. |

- **Returns:** `Document <doc_id> updated. New content:` followed by the updated text.
- **Errors:**
  - `Doc with id <doc_id> not found` if `doc_id` does not exist.
  - `Text to replace was not found in <doc_id>` if `old_str` is not in the document.

Example input:

```json
{ "doc_id": "plan.md", "old_str": "steps", "new_str": "key steps" }
```

Result:

```
Document plan.md updated. New content:
The plan outlines the key steps for the project's implementation.
```

> **Notes:**
> - Every occurrence of `old_str` in the document is replaced, not only the first.
> - Documents are kept in memory only, so edits are lost when the server stops.

### 5.3 Available documents

The documents are defined in the `docs` dictionary in `mcp_server.py`:

| Document id | Content |
|-------------|---------|
| `deposition.md` | This deposition covers the testimony of Angela Smith, P.E. |
| `report.pdf` | The report details the state of a 20m condenser tower. |
| `financials.docx` | These financials outline the project's budget and expenditures. |
| `outlook.pdf` | This document presents the projected future performance of the system. |
| `plan.md` | The plan outlines the steps for the project's implementation. |
| `spec.txt` | These specifications define the technical requirements for the equipment. |

To add a document, add a new `"id": "content"` entry to `docs`.

## 6. Chat with your documents (`main.py` + Claude CLI)

Complete step 3 first, then run:

```bash
uv run main.py
```

Type a question at the `>` prompt and press Enter:

```
> What does report.pdf say?

Response:
The report.pdf describes the state of a 20-meter condenser tower.
```

Claude can also edit documents, for example `> In plan.md, replace "steps" with "key steps"`. Each answer takes a few seconds, because a new `claude` process runs for every message. Press `Ctrl+C` to exit.

To connect more MCP servers, pass their scripts: `uv run main.py other_server.py`.

### How it works

1. `main.py` lists the MCP servers to use (`documents` → `mcp_server.py`) and creates `Claude` (`core/claude.py`).
2. For each message, `Chat.run()` (`core/chat.py`) sends the new text to `Claude.chat()`.
3. `Claude.chat()` runs `claude -p` with:
   - `--mcp-config` and `--strict-mcp-config`: use only this project's MCP servers
   - `--tools ""` and `--allowedTools mcp__documents`: only the document tools, without permission prompts
   - `--model`: the model from `CLAUDE_MODEL`
   - `--resume <session_id>`: from the second message on, so Claude remembers the conversation
4. The CLI uses your saved login, starts its own copy of `mcp_server.py`, calls `read_doc_content` or `edit_document` as needed, and returns the final answer as JSON.
5. `main.py` prints the answer as `Response:`.

