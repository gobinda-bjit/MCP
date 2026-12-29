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

3. Create `cli_project/.env` from the example file:

   ```bash
   cd cli_project
   cp .env.example .env        # Windows (cmd/PowerShell): copy .env.example .env
   ```

4. Open `.env` and set the values:

   | Variable | Required | Example | Description |
   |----------|----------|---------|-------------|
   | `CLAUDE_MODEL` | Yes | `claude-haiku-4-5` | Model the Claude CLI uses. Your Claude account must have access to it. |
   | `USE_UV` | No (default `0`) | `1` | `1` = start the MCP servers with `uv run`, `0` = with `python` |
   | `GITHUB_TOKEN` | No | `ghp_...` | GitHub token for the GitHub server. See [7.1](#71-create-a-github-token). If empty, the GitHub CLI login (`gh auth login`) is used. |

   Example `.env`:

   ```env
   CLAUDE_MODEL="claude-haiku-4-5"
   USE_UV=1
   GITHUB_TOKEN=ghp_your_classic_token_here
   ```

> **Keep `.env` private.** It is listed in `.gitignore`, so it is never committed. Commit only `.env.example`, which has placeholder values. Never share your token.

`ANTHROPIC_API_KEY` is not needed. The chat goes through your Claude CLI login. If `.env` contains it, the app removes it before starting `claude`.

# 4 Run and Test `mcp_server.py`

The Inspector is a web page where you can list and call the server's tools. It requires Node.js.

```bash
uv run mcp dev mcp_server.py
```

To test the Python client instead, run:

```bash
uv run mcp_client.py
```

It starts the server, reads the resource `docs://documents/spec.txt` and prints it:

```
These specifications define the technical requirements for the equipment.
```

To print the tools instead, uncomment `result = await _client.list_tools()` in `main()` in `mcp_client.py`.

## 5. Tools, resources and prompts in `mcp_server.py`

The server (`FastMCP("DocumentMCP")`) provides two tools, two resources (5.4) and one prompt (5.5):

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

### 5.4 Resources

Resources are read-only data that the client reads directly, without asking Claude. The chat app uses them for `@document` mentions.

| URI | Python function | MIME type | Returns |
|-----|-----------------|-----------|---------|
| `docs://documents` | `list_docs` | `application/json` | List of all document ids |
| `docs://documents/{doc_id}` | `fetch_doc` | `text/plain` | Content of one document. Error `Doc with id <doc_id> not found` if it does not exist. |

Examples:

| Read | Result |
|------|--------|
| `docs://documents` | `["deposition.md", "report.pdf", "financials.docx", "outlook.pdf", "plan.md", "spec.txt"]` |
| `docs://documents/spec.txt` | `These specifications define the technical requirements for the equipment.` |

`MCPClient.read_resource()` in `mcp_client.py` parses `application/json` resources into Python objects and returns other resources as text.

### 5.5 Prompts

Prompts are ready-made instructions. In the chat app, you run them as `/` commands.

| Prompt | Python function | Argument | Description |
|--------|-----------------|----------|-------------|
| `format` | `format_document` | `doc_id`: id of the document to format | Rewrites the content of the document in Markdown format. |

The `format` prompt tells Claude to rewrite the document with Markdown headers, bullet points and tables, save it with the `edit_document` tool, and reply with the final version of the document.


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

### Mention a document with `@`

Type `@` followed by a document id. Press Tab to complete the id.

```
> Tell me about @report.pdf

Response:
The report details the state of a 20m condenser tower.
```

The app reads the document through the `docs://documents/{doc_id}` resource and adds its content to your message, so Claude does not need to call a tool to read it.

### Run a prompt with `/`

Type `/` followed by the prompt name and a document id. Press Tab to complete the command.

```
> /format plan.md
```

Claude rewrites `plan.md` in Markdown, saves it with `edit_document`, and shows the new version.

### How it works

1. `main.py` lists the MCP servers to use (`documents` → `mcp_server.py`, `github` → `github_server.py`) and creates `Claude` (`core/claude.py`).
2. `main.py` also starts its own `MCPClient` for each server. At startup it reads `docs://documents` for `@` completion and lists the prompts of both servers for `/` completion.
3. For each message, `CliChat` (`core/cli_chat.py`) prepares the text:
   - `@doc_id`: reads the document with `read_resource()` and adds it to the message
   - `/format doc_id`: gets the prompt's messages with `get_prompt()` and uses them as the message
4. `Chat.run()` (`core/chat.py`) sends the new text to `Claude.chat()`.
5. `Claude.chat()` runs `claude -p` with:
   - `--mcp-config` and `--strict-mcp-config`: use only this project's MCP servers
   - `--tools ""` and `--allowedTools mcp__documents mcp__github`: only the MCP tools, without permission prompts
   - `--model`: the model from `CLAUDE_MODEL`
   - `--resume <session_id>`: from the second message on, so Claude remembers the conversation
6. The CLI uses your saved login, starts its own copy of `mcp_server.py`, calls `read_doc_content` or `edit_document` as needed, and returns the final answer as JSON.
7. `main.py` prints the answer as `Response:`.

## 7. GitHub server (`github_server.py`)

A second MCP server (`FastMCP("GithubMCP")`) that reads every GitHub repository your token's account can access: the ones it owns, the ones shared with it (collaborator) and organization repositories, public and private. It only reads from GitHub and never changes anything.

### What you can find out

| Area | Information | Example question |
|------|-------------|------------------|
| **Repositories** | All accessible repositories, owner, your relationship (owner, collaborator, organization), your access level, private or public | *Show all my repositories.* |
| **Repository overview** | Description, languages, default branch, topics, license, stars, forks, open PR and issue counts, latest release, last push, README summary | *What is the my-app repository about?* |
| **Branches** | All branches, default branch, which are protected | *Which branches does my-api have?* |
| **Commits** | Recent commits with message, author and date, per branch or since a date | *What changed in my-app this week?* |
| **Releases** | Releases with tag, date, pre-release | *What is the latest release of my-api?* |
| **CI / GitHub Actions** | Latest run of each workflow, failing and running workflows | *Is the CI passing on main in my-api?* |
| **Issues** | Open or closed issues with labels, assignees, comments and age; one issue with its latest comments | *Which bugs are open in my-website?* |
| **Pull requests in a repository** | Open PRs by review status (waiting for review, changes requested, approved, draft) | *How many PRs are pending review in my-app?* |
| **My pull requests (all repositories)** | PRs waiting for my review, PRs I opened, PRs assigned to me | *Which PRs are waiting for my review?* |
| **One pull request** | Details (description, branches, size, reviewers), technologies to know, issues (linked issues, conflicts, failing checks, requested changes, unresolved conversations) | *Which technologies do I need to review PR #12 in my-app? Does it have any issues?* |

### 7.1 Create a GitHub token

The server is not tied to one GitHub account. It reads every repository that the token's account can access, public and private:

- repositories the account **owns**
- repositories it was added to as a **collaborator**
- repositories of **organizations** it belongs to

Each person uses a token from their own GitHub account, so everyone sees only what GitHub allows them to see.

#### Which token type?

| Token type | Repos you own | Repos shared with you (collaborator) | Organization repos |
|------------|:---:|:---:|:---:|
| **Classic token** with `repo` scope (recommended) | ✅ | ✅ | ✅ with `read:org` |
| Fine-grained token | ✅ | ❌ | ✅ only the one organization chosen as resource owner |
| No token: GitHub CLI login (`gh auth login`) | ✅ | ✅ | ✅ |

A fine-grained token can only access repositories of **one** owner. It cannot read another person's repository even if you are a collaborator on it. To read **all** repositories you own and collaborate on, use a classic token.

#### Create a classic token (recommended)

1. Sign in to GitHub with the account whose repositories you want to read.
2. Open <https://github.com/settings/tokens/new>
   (profile picture → **Settings → Developer settings → Personal access tokens → Tokens (classic) → Generate new token (classic)**).
3. Fill in:
   - **Note:** `mcp-github-server`
   - **Expiration:** for example 90 days. Create a new token when it expires.
   - **Scopes:** tick **`repo`** (private repositories you own and collaborate on). Tick **`read:org`** too if you want organization repositories.
4. Click **Generate token** and copy it. It starts with `ghp_`. GitHub shows it **only once**.
5. Put it in `cli_project/.env` and save the file:

   ```env
   GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx
   ```

6. Restart `uv run main.py` (the servers read `.env` only when they start) and check:

   ```
   > show all my repositories
   ```

   `list_repositories` shows every repository with its `relationship` (`owner`, `collaborator` or `organization`) and your `access` level.

The `repo` scope also allows writing to repositories. The server itself only reads, but keep the token private: only in `.env`, never in code or chat.

#### Shared repository not listed?

- Accept the invitation first: <https://github.com/notifications> or the invitation email.
- Check the token type. A token starting with `github_pat_` is fine-grained and cannot see other people's repositories. Replace it with a classic token (`ghp_`).

#### Option: fine-grained token (only your own repositories)

If you only need repositories owned by your account (or one organization), a fine-grained token is more restricted and safer:

1. Open <https://github.com/settings/personal-access-tokens/new>.
2. **Resource owner:** your account (or the organization). **Repository access:** All repositories.
3. **Repository permissions → Read-only:** Pull requests, Contents, Issues, Commit statuses and Checks.
4. Generate it, copy it (it starts with `github_pat_`) and put it in `.env` as `GITHUB_TOKEN`.

#### Option: no token

Delete `GITHUB_TOKEN` from `.env` and run `gh auth login` with your account. The server then uses the GitHub CLI's token.

If `GITHUB_TOKEN` is not set, the server uses the token of your GitHub CLI login (`gh auth token`).

### 7.2 Tools

`repo` is a repository name (for example `my-app`) or `owner/repo` (for example `octocat/my-app`). A name alone is looked up among the repositories the token can access. If two of them have the same name, use `owner/repo`.

**Repositories**

| Tool | Parameters | Returns |
|------|------------|---------|
| `list_repositories` | `owner` (optional filter) | Every repository the token can access, public and private, with counts, owner, relationship (owner, collaborator, organization) and access level |
| `get_repo_overview` | `repo` | Description, languages (%), default branch, topics, license, stars, forks, open PR and issue counts, latest release, last push, first 2000 characters of the README |
| `list_branches` | `repo` | Branches, default branch, and which branches are protected |
| `list_commits` | `repo`, `branch` (optional), `since` (optional, `YYYY-MM-DD`), `limit` (default 20) | Short SHA, first line of the message, author and date |
| `list_releases` | `repo`, `limit` (default 10) | Tag, name, publish date, pre-release and draft flags |
| `get_ci_status` | `repo`, `branch` (optional) | Latest GitHub Actions run of each workflow, and lists of failing and running workflows |

**Issues**

| Tool | Parameters | Returns |
|------|------------|---------|
| `list_issues` | `repo`, `state` (`open`, `closed`, `all`), `label` (optional) | Issues (pull requests excluded) with labels, assignees, comment count and age |
| `get_issue_details` | `repo`, `issue_number` | Description, labels, assignees and the latest 10 comments |

**Pull requests**

| Tool | Parameters | Returns |
|------|------------|---------|
| `list_pending_prs` | `repo` | Open PRs with their review status (draft, waiting for review, changes requested, approved), counts, age and requested reviewers |
| `my_pull_requests` | `kind`: `review_requested` (default), `authored` or `assigned` | Open PRs across **all** accessible repositories that wait for my review, were opened by me, or are assigned to me |
| `get_pr_details` | `repo`, `pr_number` | Title, description, author, branches, size, reviewers and labels |
| `get_pr_technologies` | `repo`, `pr_number` | Languages of the changed files, frameworks and build tools, dependency changes, and whether tests, CI/CD or database migrations are touched |
| `get_pr_issues` | `repo`, `pr_number` | Linked issues, merge conflicts, failing or pending checks, requested changes, unresolved review conversations, and a `has_problems` flag |

### 7.3 Resources

| URI | Returns |
|-----|---------|
| `github://repos` | `owner/repo` names of every repository the token can access |
| `github://repos/{repo}/overview` | The same data as `get_repo_overview` |
| `github://repos/{repo}/pulls` | The same data as `list_pending_prs` |
| `github://repos/{repo}/issues` | The same data as `list_issues` (open issues) |

In resource URIs, `{repo}` is a repository name without the owner (for example `github://repos/my-app/overview`).

### 7.4 Prompts

| Prompt | Arguments | Description |
|--------|-----------|-------------|
| `review_pr` | `repo`, `pr_number` | Review brief: summary, technologies to know, issues, and a review checklist |
| `pending_reviews` | `repo` | Counts, a table of PRs waiting for review, and which one to review first |
| `my_review_queue` | none | PRs across all my repositories that wait for my review, and which one to review first |
| `repo_summary` | `repo` | Health report: purpose, activity, PRs, issues, CI, and up to 3 next steps |
| `release_notes` | `repo` | Draft release notes from the commits since the latest release, with a suggested version number |

### 7.5 Use it in the chat app

`uv run main.py` starts the GitHub server together with the documents server. Ask in plain language:

```
> Show all my repositories
> How many PRs are pending review in my-app?
> Which PRs are waiting for my review?
> Which technologies should I know to review PR #12 in my-app?
> Are there any issues in PR #12 of my-app?
> What changed in my-api since 2026-12-01?
> Is the CI passing in my-api?
> Which issues are open in my-website?
```

Replace `my-app`, `my-api` and `my-website` with the names of your own repositories, and `12` with a real PR number.

Or run the prompts as `/` commands. The words after the command fill the prompt's arguments in order:

```
> /my_review_queue
> /pending_reviews my-app
> /review_pr my-app 12
> /repo_summary my-api
> /release_notes my-website
```

### 7.6 Test it

```bash
uv run mcp dev github_server.py
```

### 7.7 Use it directly in Claude Code (optional)

```bash
claude mcp add github-prs -- uv run --directory <path-to-project>/cli_project github_server.py
```

Replace `<path-to-project>` with the absolute path of your copy of this project, for example `C:/projects/MCP` on Windows or `/home/you/MCP` on Linux and macOS.

Then ask Claude Code the same questions. The prompts appear as `/mcp__github-prs__<prompt>`, for example `/mcp__github-prs__review_pr` or `/mcp__github-prs__my_review_queue`.

