"""GitHub MCP server.

Read-only access to every repository the token's account can access: the
ones it owns, collaborates on, or sees through an organization. The token
comes from GITHUB_TOKEN in .env, or from the GitHub CLI login (gh auth login).
"""

import base64
import os
import re
import subprocess
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.prompts import base
from pydantic import Field

load_dotenv()

mcp = FastMCP("GithubMCP", log_level="ERROR")


class GitHubClient:
    """Read-only client for the GitHub REST and GraphQL APIs."""

    API_URL = "https://api.github.com"

    def __init__(self, token: Optional[str] = None):
        self._token = token
        self._http: Optional[httpx.Client] = None
        self._login: Optional[str] = None
        self._repos: Optional[list] = None

    def _get_token(self) -> str:
        if self._token:
            return self._token
        try:
            result = subprocess.run(
                ["gh", "auth", "token"],
                stdin=subprocess.DEVNULL,  # stdin is the MCP connection
                capture_output=True,
                text=True,
                timeout=15,
            )
            self._token, detail = result.stdout.strip(), result.stderr.strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            detail = str(e)
        if not self._token:
            raise RuntimeError(
                "No GitHub token found. Set GITHUB_TOKEN in .env "
                f"(or log in with 'gh auth login'). {detail}"
            )
        return self._token

    @property
    def http(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(
                base_url=self.API_URL,
                headers={
                    "Authorization": f"Bearer {self._get_token()}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "GithubMCP",
                },
                timeout=30,
            )
        return self._http

    @staticmethod
    def _check(response: httpx.Response, what: str):
        status = response.status_code
        if status == 401:
            raise RuntimeError("The GitHub token is invalid or expired.")
        if status in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0":
            raise RuntimeError("GitHub API rate limit reached. Try again later.")
        if status == 404:
            raise RuntimeError(f"{what} not found, or the token has no access to it.")
        if status >= 400:
            try:
                message = response.json().get("message", "")
            except ValueError:
                message = response.text[:200]
            raise RuntimeError(f"GitHub API error {status} for {what}: {message}")

    def get(self, path: str, params: Optional[dict] = None, what: str = "") -> Any:
        response = self.http.get(path, params=params)
        self._check(response, what or path)
        return response.json()

    def get_all(
        self, path: str, params: Optional[dict] = None, what: str = "", max_items: int = 300
    ) -> list:
        """GET a list endpoint and follow its pagination links."""
        items: list = []
        url: Optional[str] = path
        query: Optional[dict] = {**(params or {}), "per_page": min(100, max_items)}
        while url and len(items) < max_items:
            response = self.http.get(url, params=query)
            self._check(response, what or path)
            items += response.json()
            url = response.links.get("next", {}).get("url")
            query = None  # the next URL already contains the query
        return items[:max_items]

    def graphql(self, query: str, variables: dict) -> dict:
        response = self.http.post("/graphql", json={"query": query, "variables": variables})
        self._check(response, "GraphQL query")
        data = response.json()
        if data.get("errors"):
            raise RuntimeError(data["errors"][0].get("message", "GraphQL error"))
        return data["data"]

    def search(self, query: str, max_items: int = 100) -> dict:
        """Issue and PR search across every repository the token can access."""
        data = self.get(
            "/search/issues",
            {"q": query, "per_page": min(100, max_items), "sort": "created", "order": "asc"},
            what="Search",
        )
        return {"total": data["total_count"], "items": data["items"][:max_items]}

    def login(self) -> str:
        """Login of the account that owns the token."""
        if self._login is None:
            self._login = self.get("/user", what="Authenticated user")["login"]
        return self._login

    def repos(self) -> list:
        """Every repository the token can access, public and private."""
        if self._repos is None:
            self._repos = self.get_all(
                "/user/repos",
                {"affiliation": "owner,collaborator,organization_member", "sort": "updated"},
                max_items=1000,
            )
        return self._repos

    def full_name(self, repo: str) -> str:
        """'owner/repo' is kept. 'repo' is looked up among the accessible repositories."""
        repo = repo.strip().strip("/")
        if "/" in repo:
            return repo
        matches = [r["full_name"] for r in self.repos() if r["name"].lower() == repo.lower()]
        own = [m for m in matches if m.split("/")[0].lower() == self.login().lower()]
        if len(matches) == 1 or len(own) == 1:
            return (own or matches)[0]
        if matches:
            raise RuntimeError(
                f"More than one repository is named '{repo}': {', '.join(matches)}. "
                "Use 'owner/repo'."
            )
        return f"{self.login()}/{repo}"  # not accessible: the API reports it


github = GitHubClient(token=os.getenv("GITHUB_TOKEN") or None)


# ---------------------------------------------------------------- helpers

REPO = "Repository name (for example 'my-repo') or 'owner/repo'"

LANGUAGES_BY_EXTENSION = {
    ".py": "Python", ".ipynb": "Jupyter Notebook",
    ".kt": "Kotlin", ".kts": "Kotlin", ".java": "Java", ".scala": "Scala",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".jsx": "JavaScript (React)", ".ts": "TypeScript", ".tsx": "TypeScript (React)",
    ".vue": "Vue", ".svelte": "Svelte", ".html": "HTML", ".css": "CSS",
    ".scss": "SCSS", ".sass": "Sass", ".go": "Go", ".rs": "Rust", ".rb": "Ruby",
    ".php": "PHP", ".cs": "C#", ".c": "C", ".h": "C/C++", ".cpp": "C++",
    ".cc": "C++", ".hpp": "C++", ".swift": "Swift", ".m": "Objective-C",
    ".dart": "Dart", ".r": "R", ".sql": "SQL", ".sh": "Shell", ".bash": "Shell",
    ".ps1": "PowerShell", ".tf": "Terraform", ".yml": "YAML", ".yaml": "YAML",
    ".json": "JSON", ".xml": "XML", ".toml": "TOML", ".gradle": "Gradle",
    ".md": "Markdown",
}

TOOLS_BY_FILENAME = {
    "package.json": "Node.js / npm", "package-lock.json": "Node.js / npm",
    "yarn.lock": "Yarn", "pnpm-lock.yaml": "pnpm",
    "requirements.txt": "Python (pip)", "pyproject.toml": "Python packaging",
    "pipfile": "Pipenv", "uv.lock": "uv",
    "build.gradle": "Gradle", "build.gradle.kts": "Gradle",
    "settings.gradle": "Gradle", "settings.gradle.kts": "Gradle",
    "pom.xml": "Maven", "go.mod": "Go modules", "cargo.toml": "Cargo (Rust)",
    "gemfile": "Bundler (Ruby)", "composer.json": "Composer (PHP)",
    "pubspec.yaml": "Flutter / Dart", "podfile": "CocoaPods",
    "androidmanifest.xml": "Android", "dockerfile": "Docker",
    "docker-compose.yml": "Docker Compose", "docker-compose.yaml": "Docker Compose",
    "compose.yaml": "Docker Compose", "jenkinsfile": "Jenkins",
    ".gitlab-ci.yml": "GitLab CI",
}

DEPENDENCY_FILES = {
    "package.json", "requirements.txt", "pyproject.toml", "pipfile",
    "build.gradle", "build.gradle.kts", "pom.xml", "go.mod", "cargo.toml",
    "gemfile", "composer.json", "pubspec.yaml", "libs.versions.toml",
}

FAILED_CONCLUSIONS = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}

CLOSING_KEYWORDS = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.IGNORECASE
)

MY_PR_QUERIES = {
    "review_requested": "review-requested:@me",
    "authored": "author:@me",
    "assigned": "assignee:@me",
}


def _age_days(timestamp: str) -> int:
    created = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - created).days


def _percentages(sizes: dict) -> dict:
    total = sum(sizes.values()) or 1
    return {name: round(size * 100 / total, 1) for name, size in sizes.items()}


def _issue_item(issue: dict) -> dict:
    """Short form of an issue or PR from the issues or search API."""
    return {
        "repo": issue["repository_url"].split("/repos/", 1)[1],
        "number": issue["number"],
        "title": issue["title"],
        "author": issue["user"]["login"],
        "state": issue["state"],
        "labels": [label["name"] for label in issue["labels"]],
        "assignees": [a["login"] for a in issue["assignees"]],
        "comments": issue["comments"],
        "age_days": _age_days(issue["created_at"]),
        "url": issue["html_url"],
    }


def _get_pr(full_name: str, number: int) -> dict:
    return github.get(f"/repos/{full_name}/pulls/{number}", what=f"PR #{number} in {full_name}")


def _languages(full_name: str) -> dict:
    """Language mix of a repository, in percent."""
    return _percentages(github.get(f"/repos/{full_name}/languages"))


def _review_summary(reviews) -> dict:
    """Latest decision of each reviewer, from (login, state) pairs in time order."""
    latest: dict[str, str] = {}
    for login, state in reviews:
        if state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[login] = state
    return {
        "approved_by": [u for u, s in latest.items() if s == "APPROVED"],
        "changes_requested_by": [u for u, s in latest.items() if s == "CHANGES_REQUESTED"],
    }


def _pr_reviews(full_name: str, number: int) -> dict:
    reviews = github.get_all(f"/repos/{full_name}/pulls/{number}/reviews")
    return _review_summary(
        ((r["user"] or {}).get("login", "ghost"), r["state"]) for r in reviews
    )


def _access_level(permissions: dict) -> str:
    for level in ("admin", "maintain", "push", "triage", "pull"):
        if permissions.get(level):
            return "write" if level == "push" else level
    return "read"


def _list_repositories(owner: str = "") -> list[dict]:
    login = github.login().lower()
    return [
        {
            "name": r["name"],
            "full_name": r["full_name"],
            "owner": r["owner"]["login"],
            "relationship": (
                "owner" if r["owner"]["login"].lower() == login
                else "organization" if r["owner"]["type"] == "Organization"
                else "collaborator"
            ),
            "access": _access_level(r.get("permissions", {})),
            "private": r["private"],
            "language": r["language"],
            "description": r["description"],
            "updated_at": r["updated_at"],
            "url": r["html_url"],
        }
        for r in github.repos()
        if not owner or r["owner"]["login"].lower() == owner.lower()
    ]


def _repo_overview(repo: str) -> dict:
    full_name = github.full_name(repo)
    r = github.get(f"/repos/{full_name}", what=f"Repository {full_name}")
    open_prs = github.search(f"repo:{full_name} is:pr is:open", max_items=1)["total"]
    open_issues = github.search(f"repo:{full_name} is:issue is:open", max_items=1)["total"]

    try:
        release = github.get(f"/repos/{full_name}/releases/latest")
        latest_release = {
            "tag": release["tag_name"],
            "name": release["name"],
            "published_at": release["published_at"],
        }
    except RuntimeError:
        latest_release = None

    try:
        readme = github.get(f"/repos/{full_name}/readme")
        readme_text = base64.b64decode(readme["content"]).decode("utf-8", "replace")
    except RuntimeError:
        readme_text = ""

    return {
        "repo": full_name,
        "description": r["description"],
        "visibility": r["visibility"],
        "default_branch": r["default_branch"],
        "languages_percent": _languages(full_name),
        "topics": r.get("topics", []),
        "license": (r.get("license") or {}).get("name"),
        "stars": r["stargazers_count"],
        "forks": r["forks_count"],
        "open_pull_requests": open_prs,
        "open_issues": open_issues,
        "latest_release": latest_release,
        "archived": r["archived"],
        "created_at": r["created_at"],
        "last_push": r["pushed_at"],
        "readme_excerpt": readme_text[:2000],
        "url": r["html_url"],
    }


PENDING_PRS_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: 100, orderBy: {field: CREATED_AT, direction: ASC}) {
      totalCount
      nodes {
        number title isDraft createdAt url
        author { login }
        labels(first: 20) { nodes { name } }
        reviewRequests(first: 20) {
          nodes { requestedReviewer { ... on User { login } ... on Team { name } } }
        }
        latestOpinionatedReviews(first: 50) { nodes { state author { login } } }
      }
    }
  }
}
"""


def _pr_status(draft: bool, reviews: dict) -> str:
    if draft:
        return "draft"
    if reviews["changes_requested_by"]:
        return "changes requested"
    if reviews["approved_by"]:
        return "approved"
    return "waiting for review"


def _pending_prs(repo: str) -> dict:
    """Open PRs with their review status, from one GraphQL query (oldest 100)."""
    full_name = github.full_name(repo)
    owner, name = full_name.split("/", 1)
    data = github.graphql(PENDING_PRS_QUERY, {"owner": owner, "name": name})
    pulls = data["repository"]["pullRequests"]
    me = github.login().lower()

    result = []
    for pr in pulls["nodes"]:
        reviewers = [n["requestedReviewer"] or {} for n in pr["reviewRequests"]["nodes"]]
        users = [r["login"] for r in reviewers if "login" in r]
        teams = [r["name"] for r in reviewers if "name" in r]
        reviews = _review_summary(
            ((r["author"] or {}).get("login", "ghost"), r["state"])
            for r in pr["latestOpinionatedReviews"]["nodes"]
        )
        result.append(
            {
                "number": pr["number"],
                "title": pr["title"],
                "author": (pr["author"] or {}).get("login", "ghost"),
                "status": _pr_status(pr["isDraft"], reviews),
                "age_days": _age_days(pr["createdAt"]),
                "requested_reviewers": users + teams,
                "review_requested_from_you": me in [u.lower() for u in users],
                **reviews,
                "labels": [label["name"] for label in pr["labels"]["nodes"]],
                "url": pr["url"],
            }
        )

    def count(status: str) -> int:
        return sum(p["status"] == status for p in result)

    return {
        "repo": full_name,
        "open_prs": pulls["totalCount"],
        "listed": len(result),
        "waiting_for_review": count("waiting for review"),
        "changes_requested": count("changes requested"),
        "approved": count("approved"),
        "drafts": count("draft"),
        "review_requested_from_you": sum(p["review_requested_from_you"] for p in result),
        "pull_requests": result,
    }


def _list_issues(repo: str, state: str = "open", label: str = "") -> dict:
    full_name = github.full_name(repo)
    params = {"state": state, "sort": "created", "direction": "desc"}
    if label:
        params["labels"] = label
    items = github.get_all(
        f"/repos/{full_name}/issues", params, what=f"Repository {full_name}", max_items=100
    )
    issues = [_issue_item(i) for i in items if "pull_request" not in i]  # skip PRs
    return {"repo": full_name, "state": state, "count": len(issues), "issues": issues}


def _is_test_file(lower_path: str, name: str) -> bool:
    folders = lower_path.split("/")[:-1]
    return any(f in ("test", "tests", "__tests__", "spec") for f in folders) or (
        name.startswith("test_") or ".test." in name or ".spec." in name
    )


def _analyze_files(files: list) -> dict:
    """Languages, tools and areas of a PR, from its changed file paths and diffs."""
    languages: dict[str, dict] = {}
    tools: set[str] = set()
    areas = {"tests": 0, "ci_cd": 0, "dependencies": 0, "database_migrations": 0}
    dependency_changes: list[str] = []

    for f in files:
        path = f["filename"]
        lower_path = path.lower()
        name = lower_path.rsplit("/", 1)[-1]
        extension = os.path.splitext(name)[1]
        is_workflow = lower_path.startswith(".github/workflows/")

        language = LANGUAGES_BY_EXTENSION.get(extension)
        if language:
            entry = languages.setdefault(
                language, {"name": language, "files": 0, "additions": 0, "deletions": 0}
            )
            entry["files"] += 1
            entry["additions"] += f["additions"]
            entry["deletions"] += f["deletions"]

        if name in TOOLS_BY_FILENAME:
            tools.add(TOOLS_BY_FILENAME[name])
        if extension == ".tf":
            tools.add("Terraform")
        if is_workflow:
            tools.add("GitHub Actions")

        if _is_test_file(lower_path, name):
            areas["tests"] += 1
        if is_workflow or name in ("jenkinsfile", ".gitlab-ci.yml"):
            areas["ci_cd"] += 1
        if "migration" in lower_path:
            areas["database_migrations"] += 1
        if name in DEPENDENCY_FILES:
            areas["dependencies"] += 1
            for line in (f.get("patch") or "").splitlines():
                changed = line[:1] in "+-" and not line.startswith(("+++", "---"))
                if changed and line[1:].strip() and len(dependency_changes) < 40:
                    dependency_changes.append(f"{path}: {line.strip()}")

    return {
        "languages_in_pr": sorted(
            languages.values(), key=lambda x: x["additions"] + x["deletions"], reverse=True
        ),
        "frameworks_and_tools": sorted(tools),
        "areas_touched": areas,
        "dependency_changes": dependency_changes,
    }


def _ci_checks(full_name: str, sha: str) -> dict:
    """Check runs (GitHub Actions and apps) and commit statuses of one commit."""
    check_runs = github.get(
        f"/repos/{full_name}/commits/{sha}/check-runs", {"per_page": 100}
    )["check_runs"]
    statuses = github.get(f"/repos/{full_name}/commits/{sha}/status")["statuses"]
    failed = [c["name"] for c in check_runs if c["conclusion"] in FAILED_CONCLUSIONS]
    failed += [s["context"] for s in statuses if s["state"] in ("failure", "error")]
    pending = [c["name"] for c in check_runs if c["status"] != "completed"]
    pending += [s["context"] for s in statuses if s["state"] == "pending"]
    passed = len(check_runs) + len(statuses) - len(failed) - len(pending)
    return {"passed": passed, "failed": failed, "pending": pending}


PR_LINKS_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      closingIssuesReferences(first: 20) { nodes { number title state url } }
      reviewThreads(first: 100) { nodes { isResolved } }
    }
  }
}
"""


def _linked_issues_and_threads(full_name: str, pr: dict) -> tuple[list, Optional[int]]:
    """Issues the PR closes, and its number of unresolved review conversations."""
    owner, name = full_name.split("/", 1)
    linked: dict[int, dict] = {}
    unresolved: Optional[int] = None
    try:
        data = github.graphql(
            PR_LINKS_QUERY, {"owner": owner, "name": name, "number": pr["number"]}
        )["repository"]["pullRequest"]
        for issue in data["closingIssuesReferences"]["nodes"]:
            linked[issue["number"]] = {**issue, "state": issue["state"].lower()}
        unresolved = sum(not t["isResolved"] for t in data["reviewThreads"]["nodes"])
    except RuntimeError:
        pass  # fall back to the "Fixes #123" text below

    for number in {int(n) for n in CLOSING_KEYWORDS.findall(pr["body"] or "")} - linked.keys():
        try:
            issue = github.get(f"/repos/{full_name}/issues/{number}")
        except RuntimeError:
            continue
        linked[number] = {
            "number": number,
            "title": issue["title"],
            "state": issue["state"],
            "url": issue["html_url"],
        }
    return sorted(linked.values(), key=lambda i: i["number"]), unresolved


def _pr_problems(
    pr: dict, checks: dict, reviews: dict, unresolved: Optional[int]
) -> list[str]:
    merge_state = pr.get("mergeable_state") or "unknown"
    problems = []
    if pr["state"] != "open":
        problems.append(f"The PR is {'merged' if pr['merged'] else 'closed'}.")
    if pr["draft"]:
        problems.append("The PR is still a draft.")
    if pr.get("mergeable") is False or merge_state == "dirty":
        problems.append("The PR has merge conflicts with the base branch.")
    if merge_state == "behind":
        problems.append("The branch is behind the base branch.")
    if checks["failed"]:
        problems.append(f"Failing checks: {', '.join(checks['failed'])}.")
    if checks["pending"]:
        problems.append(f"Checks still running: {', '.join(checks['pending'])}.")
    if reviews["changes_requested_by"]:
        problems.append(f"Changes requested by: {', '.join(reviews['changes_requested_by'])}.")
    if unresolved:
        problems.append(f"{unresolved} unresolved review conversation(s).")
    return problems


# --------------------------------------------------------- tools: repositories


@mcp.tool(
    name="list_repositories",
    description=(
        "List every GitHub repository the token's account can access, public and "
        "private: owned, collaborator and organization repositories, with the "
        "relationship and access level. Optionally only one owner's."
    ),
)
def list_repositories(
    owner: str = Field(default="", description="Only this owner's repositories. Empty = all."),
):
    repositories = _list_repositories(owner)
    return {
        "token_account": github.login(),
        "total": len(repositories),
        "private": sum(r["private"] for r in repositories),
        "public": sum(not r["private"] for r in repositories),
        "repositories": repositories,
    }


@mcp.tool(
    name="get_repo_overview",
    description=(
        "Overview of a repository: description, languages, default branch, topics, "
        "license, stars, forks, open PR and issue counts, latest release, last push "
        "and the start of the README."
    ),
)
def get_repo_overview(repo: str = Field(description=REPO)):
    return _repo_overview(repo)


@mcp.tool(
    name="list_branches",
    description="List the branches of a repository and which ones are protected.",
)
def list_branches(repo: str = Field(description=REPO)):
    full_name = github.full_name(repo)
    default = github.get(f"/repos/{full_name}", what=f"Repository {full_name}")["default_branch"]
    branches = github.get_all(f"/repos/{full_name}/branches")
    return {
        "repo": full_name,
        "default_branch": default,
        "count": len(branches),
        "branches": [{"name": b["name"], "protected": b["protected"]} for b in branches],
    }


@mcp.tool(
    name="list_commits",
    description=(
        "List recent commits of a repository: short SHA, message, author and date. "
        "Optionally for one branch and only since a date."
    ),
)
def list_commits(
    repo: str = Field(description=REPO),
    branch: str = Field(default="", description="Branch name. Empty = default branch."),
    since: str = Field(default="", description="Only commits after this date, YYYY-MM-DD"),
    limit: int = Field(default=20, description="Maximum number of commits (1-100)"),
):
    full_name = github.full_name(repo)
    params = {}
    if branch:
        params["sha"] = branch
    if since:
        params["since"] = f"{since}T00:00:00Z"
    commits = github.get_all(
        f"/repos/{full_name}/commits", params, what=f"Repository {full_name}",
        max_items=max(1, min(limit, 100)),
    )
    return {
        "repo": full_name,
        "branch": branch or "default",
        "count": len(commits),
        "commits": [
            {
                "sha": c["sha"][:7],
                "message": c["commit"]["message"].split("\n", 1)[0],
                "author": (c["author"] or {}).get("login") or c["commit"]["author"]["name"],
                "date": c["commit"]["author"]["date"],
            }
            for c in commits
        ],
    }


@mcp.tool(
    name="list_releases",
    description="List the releases of a repository: tag, name, date and whether it is a pre-release.",
)
def list_releases(
    repo: str = Field(description=REPO),
    limit: int = Field(default=10, description="Maximum number of releases (1-100)"),
):
    full_name = github.full_name(repo)
    releases = github.get_all(
        f"/repos/{full_name}/releases", what=f"Repository {full_name}",
        max_items=max(1, min(limit, 100)),
    )
    return {
        "repo": full_name,
        "count": len(releases),
        "releases": [
            {
                "tag": r["tag_name"],
                "name": r["name"],
                "published_at": r["published_at"],
                "prerelease": r["prerelease"],
                "draft": r["draft"],
                "url": r["html_url"],
            }
            for r in releases
        ],
    }


@mcp.tool(
    name="get_ci_status",
    description=(
        "Status of the GitHub Actions workflows of a repository: the latest run of "
        "each workflow, which ones fail, and on which commit. Optionally for one branch."
    ),
)
def get_ci_status(
    repo: str = Field(description=REPO),
    branch: str = Field(default="", description="Branch name. Empty = all branches."),
):
    full_name = github.full_name(repo)
    params = {"per_page": 50, **({"branch": branch} if branch else {})}
    runs = github.get(
        f"/repos/{full_name}/actions/runs", params, what=f"Repository {full_name}"
    )["workflow_runs"]

    latest: dict[str, dict] = {}
    for run in runs:  # newest first
        latest.setdefault(run["name"], run)

    workflows = [
        {
            "workflow": name,
            "status": run["status"],
            "conclusion": run["conclusion"],
            "branch": run["head_branch"],
            "event": run["event"],
            "commit": ((run.get("head_commit") or {}).get("message") or "").split("\n", 1)[0],
            "days_ago": _age_days(run["updated_at"]),
            "url": run["html_url"],
        }
        for name, run in latest.items()
    ]
    return {
        "repo": full_name,
        "branch": branch or "all",
        "has_workflows": bool(workflows),
        "failing": [w["workflow"] for w in workflows if w["conclusion"] in FAILED_CONCLUSIONS],
        "running": [w["workflow"] for w in workflows if w["status"] != "completed"],
        "workflows": workflows,
    }


# --------------------------------------------------------------- tools: issues


@mcp.tool(
    name="list_issues",
    description=(
        "List the issues of a repository (pull requests excluded): title, author, "
        "labels, assignees, comments and age. Optionally closed issues or one label."
    ),
)
def list_issues(
    repo: str = Field(description=REPO),
    state: str = Field(default="open", description="open, closed or all"),
    label: str = Field(default="", description="Only issues with this label"),
):
    return _list_issues(repo, state, label)


@mcp.tool(
    name="get_issue_details",
    description="Get one issue: description, labels, assignees and its latest comments.",
)
def get_issue_details(
    repo: str = Field(description=REPO),
    issue_number: int = Field(description="Issue number"),
):
    full_name = github.full_name(repo)
    issue = github.get(
        f"/repos/{full_name}/issues/{issue_number}", what=f"Issue #{issue_number} in {full_name}"
    )
    comments = github.get_all(f"/repos/{full_name}/issues/{issue_number}/comments")
    return {
        **_issue_item(issue),
        "is_pull_request": "pull_request" in issue,
        "description": (issue["body"] or "")[:3000],
        "closed_at": issue["closed_at"],
        "latest_comments": [
            {"author": c["user"]["login"], "date": c["created_at"], "text": c["body"][:500]}
            for c in comments[-10:]
        ],
    }


# ---------------------------------------------------------- tools: pull requests


@mcp.tool(
    name="list_pending_prs",
    description=(
        "List the open pull requests of a repository with their review status "
        "(draft, waiting for review, changes requested, approved) and counts. "
        "Use it to answer how many PRs are pending review in a repository."
    ),
)
def list_pending_prs(repo: str = Field(description=REPO)):
    return _pending_prs(repo)


@mcp.tool(
    name="my_pull_requests",
    description=(
        "Open pull requests across ALL accessible repositories that concern me: "
        "'review_requested' (waiting for my review), 'authored' (opened by me) "
        "or 'assigned' (assigned to me)."
    ),
)
def my_pull_requests(
    kind: str = Field(
        default="review_requested", description="review_requested, authored or assigned"
    ),
):
    if kind not in MY_PR_QUERIES:
        raise ValueError(f"kind must be one of: {', '.join(MY_PR_QUERIES)}")
    result = github.search(f"is:pr is:open archived:false {MY_PR_QUERIES[kind]}")
    return {
        "account": github.login(),
        "kind": kind,
        "count": result["total"],
        "pull_requests": [_issue_item(i) for i in result["items"]],
    }


@mcp.tool(
    name="get_pr_details",
    description=(
        "Get the details of a pull request: title, description, author, branches, "
        "size, reviewers and labels."
    ),
)
def get_pr_details(
    repo: str = Field(description=REPO),
    pr_number: int = Field(description="Pull request number"),
):
    full_name = github.full_name(repo)
    pr = _get_pr(full_name, pr_number)
    return {
        "repo": full_name,
        "number": pr["number"],
        "title": pr["title"],
        "author": pr["user"]["login"],
        "state": "merged" if pr["merged"] else pr["state"],
        "draft": pr["draft"],
        "age_days": _age_days(pr["created_at"]),
        "base_branch": pr["base"]["ref"],
        "head_branch": pr["head"]["ref"],
        "description": (pr["body"] or "")[:3000],
        "commits": pr["commits"],
        "changed_files": pr["changed_files"],
        "additions": pr["additions"],
        "deletions": pr["deletions"],
        "comments": pr["comments"] + pr["review_comments"],
        "requested_reviewers": [u["login"] for u in pr["requested_reviewers"]],
        "labels": [label["name"] for label in pr["labels"]],
        "url": pr["html_url"],
    }


@mcp.tool(
    name="get_pr_technologies",
    description=(
        "Find the technologies a reviewer needs to know for a pull request: "
        "languages of the changed files, frameworks and build tools, dependency "
        "changes, and whether tests, CI/CD or database migrations are touched."
    ),
)
def get_pr_technologies(
    repo: str = Field(description=REPO),
    pr_number: int = Field(description="Pull request number"),
):
    full_name = github.full_name(repo)
    files = github.get_all(
        f"/repos/{full_name}/pulls/{pr_number}/files",
        what=f"PR #{pr_number} in {full_name}",
        max_items=1000,
    )
    return {
        "repo": full_name,
        "pr_number": pr_number,
        "changed_files": len(files),
        **_analyze_files(files),
        "repo_languages_percent": _languages(full_name),
        "files": [
            {
                "filename": f["filename"],
                "status": f["status"],
                "additions": f["additions"],
                "deletions": f["deletions"],
            }
            for f in files[:50]
        ],
    }


@mcp.tool(
    name="get_pr_issues",
    description=(
        "Check a pull request for issues: linked GitHub issues, merge conflicts, "
        "failing or pending CI checks, reviewers who requested changes, and "
        "unresolved review conversations."
    ),
)
def get_pr_issues(
    repo: str = Field(description=REPO),
    pr_number: int = Field(description="Pull request number"),
):
    full_name = github.full_name(repo)
    pr = _get_pr(full_name, pr_number)
    checks = _ci_checks(full_name, pr["head"]["sha"])
    reviews = _pr_reviews(full_name, pr_number)
    linked_issues, unresolved = _linked_issues_and_threads(full_name, pr)
    problems = _pr_problems(pr, checks, reviews, unresolved)

    return {
        "repo": full_name,
        "pr_number": pr_number,
        "title": pr["title"],
        "has_problems": bool(problems),
        "problems": problems,
        "linked_issues": linked_issues,
        "merge_state": pr.get("mergeable_state") or "unknown",
        "checks": checks,
        **reviews,
        "unresolved_review_conversations": unresolved,
        "url": pr["html_url"],
    }


# -------------------------------------------------------------- resources


@mcp.resource("github://repos", mime_type="application/json")
def repos_resource() -> list[str]:
    return [r["full_name"] for r in _list_repositories()]


@mcp.resource("github://repos/{repo}/overview", mime_type="application/json")
def overview_resource(repo: str) -> dict:
    return _repo_overview(repo)


@mcp.resource("github://repos/{repo}/pulls", mime_type="application/json")
def pulls_resource(repo: str) -> dict:
    return _pending_prs(repo)


@mcp.resource("github://repos/{repo}/issues", mime_type="application/json")
def issues_resource(repo: str) -> dict:
    return _list_issues(repo)


# ---------------------------------------------------------------- prompts


@mcp.prompt(name="review_pr", description="Prepare a review brief for a pull request.")
def review_pr(
    repo: str = Field(description=REPO),
    pr_number: str = Field(description="Pull request number"),
) -> list[base.Message]:
    return [base.UserMessage(f"""
Prepare me to review pull request #{pr_number} in the GitHub repository "{repo}".

Use the tools get_pr_details, get_pr_technologies and get_pr_issues. Then reply with:

1. Summary: what the PR changes and why, in 2-3 sentences.
2. Technologies to know: languages, frameworks and tools I need to understand, most important first.
3. Issues: linked issues, merge conflicts, failing checks, requested changes and unresolved conversations. Say clearly if there are none.
4. Review checklist: 3-6 specific things to check in this PR.

Keep it short and concrete.
""")]


@mcp.prompt(
    name="pending_reviews",
    description="Summarize the pull requests waiting for review in a repository.",
)
def pending_reviews(repo: str = Field(description=REPO)) -> list[base.Message]:
    return [base.UserMessage(f"""
Show the pull requests that are pending review in the GitHub repository "{repo}".

Use the list_pending_prs tool. Reply with:

1. Counts: open PRs, waiting for review, changes requested, approved, drafts.
2. A table of the PRs waiting for review: number, title, author, age in days, requested reviewers.
3. Which PR to review first and why (oldest, review requested from me, or small).
""")]


@mcp.prompt(
    name="my_review_queue",
    description="Pull requests across all my repositories that wait for my review.",
)
def my_review_queue() -> list[base.Message]:
    return [base.UserMessage("""
Show the pull requests across all my GitHub repositories that are waiting for my review.

Use the my_pull_requests tool with kind "review_requested". Reply with:

1. How many PRs wait for my review.
2. A table: repository, number, title, author, age in days.
3. Which one to review first and why.

If there are none, say so, and also list my own open PRs (kind "authored").
""")]


@mcp.prompt(
    name="repo_summary",
    description="Health report of a repository: activity, PRs, issues, CI and releases.",
)
def repo_summary(repo: str = Field(description=REPO)) -> list[base.Message]:
    return [base.UserMessage(f"""
Give me a health report of the GitHub repository "{repo}".

Use the tools get_repo_overview, list_pending_prs, list_issues, get_ci_status and list_commits (limit 10). Reply with:

1. What the repository is: purpose, main languages, default branch, latest release.
2. Activity: last push and the most recent commits.
3. Pull requests: counts by review status, and the oldest one waiting for review.
4. Issues: number of open issues and the most important ones.
5. CI: failing or running workflows, or "all passing" / "no workflows".
6. Attention needed: up to 3 concrete next steps.

Keep it short.
""")]


@mcp.prompt(
    name="release_notes",
    description="Draft release notes from the commits since the latest release.",
)
def release_notes(repo: str = Field(description=REPO)) -> list[base.Message]:
    return [base.UserMessage(f"""
Draft release notes for the next release of the GitHub repository "{repo}".

1. Use list_releases (limit 1) to find the latest release and its date.
2. Use list_commits with "since" set to that date (limit 100). If there is no release, use the last 50 commits.
3. Group the changes into Features, Fixes and Other, one short line each. Skip merge commits.
4. Suggest the next version number (semantic versioning) and say why.
""")]


if __name__ == "__main__":
    mcp.run(transport="stdio")
