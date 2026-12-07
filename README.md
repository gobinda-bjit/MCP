# MCP

## 1. Prerequisites

Install these tools first:

| Tool | Version | Needed for | Install |
|------|---------|-----------|---------|
| Python | 3.10 – 3.13 | Running the server and client | https://www.python.org/downloads/ |
| uv | latest | Managing the virtual environment and running scripts (recommended) | `pip install uv` |
| Node.js | 18+ | Only for the MCP Inspector (testing the server in a browser) | https://nodejs.org/ |


Check what is installed:

```bash
python --version
uv --version
node --version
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

# 4 Run and Test `mcp_server.py`

The Inspector is a web page where you can list and call the server's tools. It requires Node.js.

```bash
uv run mcp dev mcp_server.py
```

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
