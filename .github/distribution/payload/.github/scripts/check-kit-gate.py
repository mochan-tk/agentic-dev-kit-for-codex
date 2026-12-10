#!/usr/bin/env python3
"""Read-only PR sensor. Run the exact base controls and treat the PR as Git data."""
import argparse
import base64
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import sys
import time
from urllib.parse import quote


class GateError(RuntimeError):
    """A bounded diagnostic safe to publish in the check result."""


def require(value, message):
    if not value:
        raise GateError(message)


def command(argv, *, env=None, limit=8 * 1024 * 1024, timeout=60):
    """Bound stdout and time. Never publish raw subprocess output or Git credentials."""
    with subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as proc:
        try:
            with selectors.DefaultSelector() as reader:
                reader.register(proc.stdout, selectors.EVENT_READ)
                end = time.monotonic() + timeout
                output = bytearray()
                while True:
                    remaining = end - time.monotonic()
                    require(remaining > 0 and reader.select(remaining), "observation timed out")
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    require(len(output) + len(chunk) <= limit, "observation exceeded byte bound")
                    output.extend(chunk)
                require(proc.wait(timeout=max(0.01, end - time.monotonic())) == 0,
                        "required read failed")
                return bytes(output)
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


def git_bytes(*args, limit=8 * 1024 * 1024):
    return command(["git", "--no-replace-objects", *args], limit=limit)


def read_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result

    def invalid(_constant):
        raise GateError("invalid JSON constant")

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise GateError("invalid JSON observation") from exc


def api(repo, resource, *, pages=False):
    flags = ["--paginate", "--slurp"] if pages else []
    raw = command(["gh", "api", "--method", "GET", *flags, f"repos/{repo}/{resource}"])
    data = read_json(raw)
    if pages:
        require(isinstance(data, list) and all(isinstance(p, list) for p in data),
                "incomplete API page evidence")
        return [item for page in data for item in page]
    return data


def positive(value):
    return type(value) is int and value > 0


def repo_name(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", value)
            and value.split("/")[-1] not in (".", ".."), "invalid repository name")
    return value.lower()


def pr_snapshot(pr):
    require(isinstance(pr, dict) and positive(pr.get("number")), "invalid PR identity")
    branches = []
    for which in ("base", "head"):
        side = pr.get(which)
        require(isinstance(side, dict) and isinstance(side.get("repo"), dict),
                "missing PR repository")
        sha, branch = side.get("sha"), side.get("ref")
        repo = side["repo"]
        require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha)
                and positive(repo.get("id")), "invalid PR commit or repository ID")
        require(isinstance(branch, str) and branch and len(branch) <= 1024
                and all(ord(c) >= 33 and ord(c) != 127 for c in branch),
                "invalid PR branch")
        branches.append((sha, branch, repo["id"], repo_name(repo.get("full_name"))))
    user = pr.get("user")
    require(isinstance(user, dict) and isinstance(user.get("login"), str)
            and re.fullmatch(r"[A-Za-z0-9_-]+(?:\[bot\])?", user["login"])
            and isinstance(user.get("type"), str), "invalid PR author")
    body, title = pr.get("body"), pr.get("title")
    require((body is None or isinstance(body, str)) and isinstance(title, str),
            "invalid PR body or title")
    return (pr["number"], *branches, body or "", title, user["login"], user["type"])


def invocation():
    require(os.environ.get("GITHUB_EVENT_NAME") in ("pull_request", "pull_request_target")
            and os.environ.get("GH_HOST", "github.com") == "github.com"
            and os.environ.get("GITHUB_API_URL", "https://api.github.com") == "https://api.github.com",
            "unsupported trigger or GitHub host")
    repo = repo_name(os.environ.get("GH_REPO") or os.environ.get("GITHUB_REPOSITORY"))
    with open(os.environ["GITHUB_EVENT_PATH"], "rb") as stream:
        raw = stream.read(4 * 1024 * 1024 + 1)
    require(len(raw) <= 4 * 1024 * 1024, "event exceeds byte bound")
    event = read_json(raw)
    require(isinstance(event, dict) and event.get("action") in
            ("opened", "synchronize", "reopened", "edited"), "unsupported PR event action")
    identity = pr_snapshot(event.get("pull_request"))
    number, base = identity[:2]
    event_repo = event.get("repository")
    require(positive(event.get("number")) and number == event["number"]
            and isinstance(event_repo, dict) and positive(event_repo.get("id"))
            and base[2] == event_repo["id"] and repo_name(event_repo.get("full_name")) == base[3] == repo
            and os.environ.get("PR_NUMBER", str(number)) == str(number)
            and os.environ.get("PR_HEAD_SHA", identity[2][0]) == identity[2][0],
            "event does not identify the selected repository/PR")
    require(pr_snapshot(api(repo, f"pulls/{number}")) == identity, "current PR differs from event")
    return repo, identity


def pr_merge_base(base, head):
    bases = git_bytes("merge-base", "--all", base, head).splitlines()
    require(len(bases) == 1 and re.fullmatch(b"[0-9a-f]{40}", bases[0]),
            "unique PR merge base unavailable")
    return bases[0].decode("ascii")


def fetch_pr(repo, number, base, head):
    origin = git_bytes("remote", "get-url", "origin").decode().strip().lower()
    require(origin in (f"https://github.com/{repo}", f"https://github.com/{repo}.git"),
            "base checkout origin differs from GitHub repository")
    env = os.environ.copy()
    token = env.get("GH_TOKEN") or env.get("GITHUB_TOKEN")
    if token:
        # Set only for this process and this trusted HTTPS origin. No token in
        # the command line, URL, repository config or printed diagnostics.
        auth = base64.b64encode(("x-access-token:" + token).encode()).decode("ascii")
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
                   GIT_CONFIG_VALUE_0="AUTHORIZATION: basic " + auth)
    env["GIT_TERMINAL_PROMPT"] = "0"
    shallow = git_bytes("rev-parse", "--is-shallow-repository").strip()
    require(shallow in (b"true", b"false"), "cannot determine Git history depth")
    extra = ["--unshallow"] if shallow == b"true" else []
    ref = f"refs/kit-gate-data/pr/{number}"
    command(["git", "--no-replace-objects", "-c", "http.followRedirects=false", "fetch",
             "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head", *extra,
             "origin", base, f"+refs/pull/{number}/head:{ref}"], env=env, timeout=240)
    require(git_bytes("rev-parse", "--verify", ref).strip() == head.encode(), "fetched PR head changed")


def clean_path(path):
    return (path and len(path.encode()) <= 4096 and "\\" not in path
            and not re.match(r"^[A-Za-z]:/", path)
            and all(part not in ("", ".", "..") for part in path.split("/"))
            and all(ord(c) >= 32 and ord(c) != 127 for c in path))


def changed_paths(base, head):
    ancestor = pr_merge_base(base, head)
    raw = git_bytes("diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
                    "--name-status", "--find-renames", "-z", ancestor, head, "--")
    fields = raw.split(b"\0")
    require(fields.pop() == b"", "truncated Git diff")
    changes = []
    parts = iter(fields)
    for field in parts:
        require(re.fullmatch(b"(?:[ADMT]|R[0-9]{1,3})", field), "unsupported Git change")
        status = chr(field[0])
        path = next(parts, b"").decode("utf-8")
        require(clean_path(path), "invalid or unreadable Git path")
        old = None if status == "A" else path
        new = None if status == "D" else path
        if status == "R":
            new = next(parts, b"").decode("utf-8")
            require(clean_path(new), "invalid rename destination")
        changes.append((status, old, new))
    return changes


def active_lines(body):
    """Ignore Markdown examples, quotes and HTML comments when reading declarations."""
    fence = None
    comment = False
    for raw in body.splitlines():
        if not comment and raw.startswith(("    ", "\t", ">")):
            # In an ownership section, an indented bullet is malformed, not
            # another grant. Yield a sentinel rather than silently accepting it.
            if not fence and not comment and raw.lstrip().startswith("- "):
                yield "  - "
            continue
        text = raw
        if fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", text):
                fence = None
            continue
        if not comment:
            start = re.match(r" {0,3}(`{3,}|~{3,})", text)
            if start:
                fence = start.group(1)
                continue
        line = ""
        while text:
            if comment:
                _, stop, text = text.partition("-->")
                comment = not stop
            else:
                prefix, start, text = text.partition("<!--")
                line += prefix
                comment = bool(start)
        yield line


TASK_LINK = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?)[ \t]+"
                       r"(?:[A-Za-z]+[ \t]+)?#([1-9][0-9]{0,14})\b", re.I | re.ASCII)


def primary_task(body):
    for line in active_lines(body):
        # A code-span example does not declare a relationship.
        line = re.sub(r"(`+).*?\1", "", line)
        link = TASK_LINK.search(line)
        if link:
            return int(link.group(1))
    return None


def ritual_task(body):
    """Use the installed ritual's raw, line-oriented primary-link grammar."""
    # Match check-task-ritual.sh under the same locale, including its optional
    # qualifier, unbounded digits and raw Markdown. Supply PR text only on stdin.
    require("\0" not in body, "invalid NUL in PR body")
    grammar = r"(close[sd]?|fix(e[sd])?|resolve[sd]?|refs?)[[:space:]]+([A-Za-z]+[[:space:]]+)?#[0-9]+"
    result = subprocess.run(["grep", "-m1", "-oiE", grammar], input=body.encode("utf-8"),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
    require(result.returncode in (0, 1), "installed ritual selector unavailable")
    if result.returncode == 1:
        return None
    number = result.stdout.partition(b"\n")[0].rpartition(b"#")[2]
    require(number.isdigit(), "invalid installed ritual selector result")
    return number.decode("ascii")


def task_snapshot(repo, number):
    task = api(repo, f"issues/{number}")
    require(isinstance(task, dict) and positive(task.get("number")) and task["number"] == number
            and "pull_request" not in task and task.get("state") in ("open", "closed")
            and isinstance(task.get("labels"), list)
            and all(isinstance(label, dict) and isinstance(label.get("name"), str)
                    and label["name"] for label in task["labels"])
            and isinstance(task.get("body"), str), "invalid linked Issue evidence")
    return (task["body"], tuple(sorted(label["name"] for label in task["labels"])), task["state"])


def valid_pattern(segment):
    if segment == "**":
        return
    require("**" not in segment, "recursive glob must occupy a whole segment")
    # Match the documented shell-style classes. Reject unbalanced lists and
    # descending ranges rather than translating a broken grant to a literal.
    pos = 0
    while pos < len(segment):
        char = segment[pos]
        if char == "]":
            raise GateError("unmatched ownership character class")
        if char != "[":
            pos += 1
            continue
        end = segment.find("]", pos + 1)
        require(end >= 0, "unterminated ownership character class")
        chars = segment[pos + 1:end]
        if chars.startswith("!"):
            chars = chars[1:]
        require(chars and "[" not in chars and not chars.startswith("^"),
                "invalid ownership character class")
        for index, char in enumerate(chars[1:-1], start=1):
            if char == "-":
                require(chars[index - 1] <= chars[index + 1], "descending ownership character range")
        pos = end + 1


def declarations(body):
    found = False
    inside = False
    grants = []
    for line in active_lines(body):
        if re.fullmatch(r"#{2,3}[ \t]+File ownership[ \t]*", line):
            require(not found, "duplicate File ownership section")
            found = inside = True
            continue
        if re.match(r"#{1,6}[ \t]+", line):
            inside = False
        if not inside or not line.strip():
            continue
        require(line.startswith("- "), "invalid ownership bullet")
        item = line[2:]
        if len(item) >= 2 and item[0] == item[-1] == "`":
            item = item[1:-1]
        else:
            require(not any(c.isspace() for c in item), "quote paths containing spaces with a code span")
        require("`" not in item, "malformed ownership code span")
        path = item.removeprefix("./")
        require(clean_path(path), "invalid ownership path")
        segments = tuple(path.split("/"))
        for segment in segments:
            valid_pattern(segment)
        grants.append(segments)
    require(found and grants, "missing or empty File ownership section")
    return grants


def owns(grant, path):
    # Each state is a segment position. ** may consume zero or many segments.
    def closure(states):
        for index in range(len(grant)):
            if index in states and grant[index] == "**":
                states.add(index + 1)
        return states

    states = closure({0})
    for part in path.split("/"):
        following = set()
        for i in states:
            if i < len(grant):
                if grant[i] == "**":
                    following.add(i)
                elif fnmatch.fnmatchcase(part, grant[i]):
                    following.add(i + 1)
        states = closure(following)
        if not states:
            break
    return len(grant) in states


RITUAL = ".github/scripts/check-task-ritual.sh"
LEGACY_BOTS = ("dependabot[bot]", "renovate[bot]", "github-actions[bot]")


def legacy_disposition(pr):
    number, base, _, _, _, author, _ = pr
    script = Path(RITUAL)
    row = git_bytes("ls-tree", "-z", base[0], "--", RITUAL)
    match = re.fullmatch(rb"100644 blob ([a-f0-9]{40})\t" + re.escape(RITUAL.encode()) + rb"\0", row)
    require(match and not any(p.is_symlink() for p in (script, *script.parents))
            and script.is_file() and script.read_bytes() == git_bytes("cat-file", "blob", match[1].decode()),
            "trusted base ritual unavailable")
    env = dict(os.environ, GH_REPO=base[3], RITUAL_EXEMPT_BOTS=" ".join(LEGACY_BOTS))
    try:
        out = command(["bash", RITUAL, str(number)], env=env, timeout=180).decode("utf-8")
    except GateError:
        return None
    prefix = f"PASS: PR #{number} "
    expected = {
        prefix + "adopts the source-first scaffold; complete exact-base absence and installed payload anchor verified.":
            "initial-adoption",
        prefix + "is the onboarding evidence PR; exact adopted base, changed tuned instructions, bounded outputs and unchanged PR bindings verified.":
            "onboarding",
    }
    if author in LEGACY_BOTS:
        expected[prefix + f"is authored by allowlisted bot {author}; dependency bots do not hold sessions."] = "dependency-bot"
    lines = out.splitlines()
    return expected.get(lines[-1]) if lines else None


def task_checks(repo, pr, changes, kit):
    _, _, _, body, title, author, _ = pr
    number = primary_task(body)
    disposition = "kit-upgrade" if kit else "ordinary"
    if not kit and (not number or author in LEGACY_BOTS or title.startswith("scaffold: onboard ")):
        disposition = legacy_disposition(pr) or "ordinary"
    if disposition != "ordinary":
        return disposition, [("CONTRACT_LINKAGE", "SKIP", disposition),
                             ("DIFF_OWNS", "SKIP", disposition)], None
    try:
        legacy_number = ritual_task(body)
    except (GateError, OSError, UnicodeError, subprocess.TimeoutExpired):
        return disposition, [("CONTRACT_LINKAGE", "UNCHECKABLE", "installed ritual selector unavailable"),
                             ("DIFF_OWNS", "UNCHECKABLE", "no verified linked Task")], None
    if legacy_number != (str(number) if number is not None else None):
        return disposition, [("CONTRACT_LINKAGE", "FAIL", "primary Task link differs from installed ritual selector"),
                             ("DIFF_OWNS", "UNCHECKABLE", "no verified linked Task")], None
    if number is None:
        return disposition, [("CONTRACT_LINKAGE", "FAIL", "no primary linked Task or verified exemption"),
                             ("DIFF_OWNS", "UNCHECKABLE", "no linked Task ownership")], None
    try:
        task = task_snapshot(repo, number)
    except (GateError, OSError):
        return disposition, [("CONTRACT_LINKAGE", "UNCHECKABLE", "linked issue unavailable or malformed"),
                             ("DIFF_OWNS", "UNCHECKABLE", "no verified linked Task")], None
    if "type:task" not in task[1] or "type:epic" in task[1]:
        return disposition, [("CONTRACT_LINKAGE", "FAIL", "linked issue is not exclusively a Task"),
                             ("DIFF_OWNS", "UNCHECKABLE", "no verified linked Task")], (number, task)
    rows = [("CONTRACT_LINKAGE", "PASS", f"linked Task #{number}")]
    try:
        grants = declarations(task[0])
        paths = {path for _, old, new in changes for path in (old, new) if path is not None}
        count = sum(not any(owns(grant, path) for grant in grants) for path in paths)
        rows.append(("DIFF_OWNS", "FAIL" if count else "PASS",
                     f"{count} changed path(s) outside Task ownership" if count else
                     f"all {len(paths)} changed paths inside Task ownership"))
    except GateError as exc:
        rows.append(("DIFF_OWNS", "UNCHECKABLE", str(exc)))
    return disposition, rows, (number, task)


# These are installed names from this release, not grants from a proposed lock.
# Additions to the kit's published inventory need review in the trusted base
# before the new names qualify for a Task-less upgrade.
KNOWN_KIT_PATHS = frozenset("""
.agents/skills/context-collection/SKILL.md
.agents/skills/context-distillation/SKILL.md
.agents/skills/plan-management/SKILL.md
.agents/skills/plan-management/scripts/frontier.sh
.agents/skills/plan-management/scripts/new-task.sh
.agents/skills/plan-management/templates/epic-body.md
.agents/skills/plan-management/templates/task-body.md
.agents/skills/project-onboarding/SKILL.md
.agents/skills/retro/SKILL.md
.agents/skills/session-orchestration/SKILL.md
.agents/skills/task-routing/SKILL.md
.agents/skills/verification/SKILL.md
.codex/agents/orchestrator.toml
.codex/agents/planner.toml
.codex/agents/reviewer.toml
.gitattributes
.github/ISSUE_TEMPLATE/ai-task.yml
.github/ISSUE_TEMPLATE/config.yml
.github/ISSUE_TEMPLATE/epic.yml
.github/PULL_REQUEST_TEMPLATE.md
.github/codex-instructions.md
.github/connectors/CONNECTOR-TEMPLATE.md
.github/connectors/README.md
.github/connectors/builtin.md
.github/connectors/speckit.md
.github/docs/agreements/README.md
.github/docs/agreements/adr/ADR-0000-template.md
.github/docs/agreements/glossary.md
.github/docs/agreements/non-goals.md
.github/docs/agreements/requirements.md
.github/docs/agreements/retro-log.md
.github/docs/context/README.md
.github/instructions/code-review.instructions.md
.github/instructions/docs.instructions.md
.github/scripts/check-task-ritual.sh
.github/scripts/ownership-overlap.sh
.github/scripts/run.ps1
.github/scripts/setup-labels.sh
.github/scripts/setup-project.sh
.github/scripts/setup-ruleset.sh
.github/scripts/setup-sources.sh
.github/scripts/tuning-status.sh
.gitignore
AGENTS.md
README.md
SCAFFOLD-CHANGELOG.md
docs/agreements/adr/ADR-0003-two-tier-task-execution.md
.github/workflows/kit-gate.yml
.github/scripts/check-kit-gate.py
""".split())

ADOPTER_LOCK = ".agentic/kit.lock.json"
GATE_CONTROLS = frozenset((
    ".github/workflows/kit-gate.yml", ".github/scripts/check-kit-gate.py",
    ".github/scripts/check-task-ritual.sh", ADOPTER_LOCK,
))
OWNER_FILES = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")


def control_entries(revision, paths):
    """Fetch exact entries, including mode and type, with literal Git pathspecs."""
    paths = sorted(set(paths))
    entries = {}
    for offset in range(0, len(paths), 64):
        batch = paths[offset:offset + 64]
        raw = git_bytes("--literal-pathspecs", "ls-tree", "--full-tree", "-z",
                        revision, "--", *batch)
        for row in raw.split(b"\0"):
            if row:
                metadata, path = row.split(b"\t", 1)
                entries[path.decode("utf-8")] = tuple(metadata.decode("ascii").split())
    return entries


def lock_document(revision, verify_tree):
    """kit-lock/v1 as emitted by v2. Source hashes need not equal seed bytes."""
    entry = control_entries(revision, [ADOPTER_LOCK]).get(ADOPTER_LOCK)
    if entry is None:
        return None
    if entry[:2] != ("100644", "blob"):
        raise ValueError("expected a regular mode-100644 adopter lock")
    raw = git_bytes("cat-file", "blob", entry[2], limit=1024 * 1024)
    try:
        lock = read_json(raw)
    except GateError as exc:
        raise ValueError("invalid adopter lock JSON") from exc
    if not (isinstance(lock, dict) and set(lock) == {"schema", "origin", "release", "paths"}
            and lock["schema"] == "kit-lock/v1" and lock["origin"] == "agentic-dev-kit-for-codex"
            and isinstance(lock["release"], str) and re.fullmatch(r"sha256:[0-9a-f]{64}", lock["release"])
            and isinstance(lock["paths"], dict) and lock["paths"]):
        raise ValueError("invalid adopter lock schema, origin, release or paths")
    for path, row in lock["paths"].items():
        if (not clean_path(path) or any(p.lower() == ".git" for p in path.split("/"))
                or path == ADOPTER_LOCK or not isinstance(row, dict)
                or set(row) != {"class", "blob", "release_sha256"}
                or row["class"] not in ("engine", "seed") or not isinstance(row["blob"], str)
                or not re.fullmatch(r"[0-9a-f]{40}", row["blob"])
                or not isinstance(row["release_sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["release_sha256"])):
            raise ValueError("invalid adopter lock path record")
    if verify_tree:
        entries = control_entries(revision, lock["paths"])
        engine_digests = {}
        for path, row in lock["paths"].items():
            oid = row["blob"]
            if entries.get(path) != ("100644", "blob", oid):
                raise ValueError("proposed Git mode, type or blob differs from lock: " + path)
            if row["class"] == "engine":
                if oid not in engine_digests:
                    data = git_bytes("cat-file", "blob", oid, limit=1024 * 1024)
                    engine_digests[oid] = hashlib.sha256(data).hexdigest()
                if engine_digests[oid] != row["release_sha256"]:
                    raise ValueError("engine contents differ from release_sha256: " + path)
    return lock


def changed_names(changes):
    return {path for _, old, new in changes for path in (old, new) if path is not None}


def kit_ref(head_ref, same_repo):
    return same_repo and re.fullmatch(r"refs/heads/kit/sha256-[0-9a-f]{64}", head_ref)


def matches_kit(base, head_ref, changes, proposed):
    if proposed is None or head_ref != "refs/heads/kit/" + proposed["release"].replace(":", "-", 1):
        return False
    names = changed_names(changes)
    if ADOPTER_LOCK not in names:
        return False
    previous = lock_document(base, verify_tree=False)
    old = set(previous["paths"]) if previous else set()
    new = set(proposed["paths"])
    if not new <= (old | KNOWN_KIT_PATHS):
        return False
    # A removed lock entry can only authorize deletion of its old path. A
    # modified application file cannot masquerade as a retired kit payload.
    for _, before, after in changes:
        if before and before not in (ADOPTER_LOCK, ".gitattributes") and before not in (old | new):
            return False
        if after and after not in (ADOPTER_LOCK, ".gitattributes") and after not in new:
            return False
    return True


def classify_kit(base, head, head_ref, same_repo, changes):
    if not kit_ref(head_ref, same_repo):
        return False
    try:
        return matches_kit(base, head_ref, changes, lock_document(head, verify_tree=True))
    except ValueError:
        return False


def owner_controls(base):
    entries = control_entries(base, OWNER_FILES)
    protected = set(GATE_CONTROLS)
    # An earlier candidate would shadow the selected file if introduced in a PR.
    for name in OWNER_FILES:
        protected.add(name)
        if name in entries:
            return protected, name, entries[name]
    return protected, None, None


def covering_pattern(pattern, path):
    """Fail closed outside a small CODEOWNERS subset; last matching entry wins."""
    if pattern == "*":
        return True
    if not re.fullmatch(r"/?[A-Za-z0-9_.*?/-]+", pattern):
        raise GateError("unsupported CODEOWNERS pattern")
    anchored = pattern.startswith("/")
    pattern = pattern.removeprefix("/")
    basename_only = "/" not in pattern.rstrip("/")
    directory = pattern.endswith("/") or pattern.endswith("/**")
    if directory:
        pattern = pattern.removesuffix("/**").rstrip("/")
    parts = pattern.split("/")
    if any(p in ("", ".", "..") or "**" in p for p in parts):
        raise GateError("unsupported CODEOWNERS pattern")
    target = path.split("/")
    if directory:
        target = target[:-1]
    if basename_only and not anchored:
        return any(fnmatch.fnmatchcase(part, parts[0]) for part in target)
    if directory:
        return (len(target) >= len(parts) and
                all(fnmatch.fnmatchcase(part, pat) for part, pat in zip(target, parts)))
    if len(target) != len(parts):
        # Literal directory rules without a trailing slash also own descendants.
        return (len(target) > len(parts) and not any("*" in p or "?" in p for p in parts)
                and target[:len(parts)] == parts)
    return all(fnmatch.fnmatchcase(part, pat) for part, pat in zip(target, parts))


def verify_control_owners(base, owner_path, entry, scope, get_rules):
    if not owner_path:
        raise ValueError("base has no CODEOWNERS file")
    if entry[:2] != ("100644", "blob"):
        raise GateError("base CODEOWNERS is not a regular file")
    data = git_bytes("cat-file", "blob", entry[2], limit=3_000_000).decode("utf-8")
    owned = set()
    for line in data.splitlines():
        fields = re.split(r"(?:^|\s)#", line, maxsplit=1)[0].split()
        if not fields:
            continue
        pattern, *owners = fields
        if any(not re.fullmatch(r"@[A-Za-z0-9][A-Za-z0-9-]*(?:/[A-Za-z0-9_.-]+)?", name)
               for name in owners):
            raise GateError("unsupported CODEOWNERS entry")
        for path in scope:
            if covering_pattern(pattern, path):
                if owners:
                    owned.add(path)
                else:
                    owned.discard(path)
    missing = sorted(scope - owned)
    if missing:
        raise ValueError("base CODEOWNERS has no matching owner for " + missing[0])
    if get_rules is None:
        raise GateError("effective rule observation unavailable")
    rules = get_rules()
    if not isinstance(rules, list) or not all(isinstance(rule, dict) and
                                              isinstance(rule.get("type"), str) for rule in rules):
        raise GateError("effective rules unreadable")
    policies = [rule.get("parameters") for rule in rules if rule["type"] == "pull_request"]
    if not all(isinstance(p, dict) and type(p.get("require_code_owner_review")) is bool
               and type(p.get("dismiss_stale_reviews_on_push")) is bool
               and type(p.get("required_approving_review_count")) is int
               and p["required_approving_review_count"] >= 0 for p in policies):
        raise GateError("effective PR review fields unreadable")
    if not (any(p["require_code_owner_review"] for p in policies)
            and any(p["dismiss_stale_reviews_on_push"] for p in policies)
            and any(p["required_approving_review_count"] >= 1 for p in policies)):
        raise ValueError("effective rules lack required, current-revision code-owner review")


TEST_SKIP_MARKER = re.compile(
    rb"@unittest\.skip(?:If|Unless)?\b|\bpytest\.mark\.skip(?:if)?\b|"
    rb"\b(?:xit|xdescribe)\s*\(|\.skip\s*\("
)


def test_path(path):
    if path is None:
        return False
    name = path.rsplit("/", 1)[-1]
    return ("tests" in path.split("/") or
            any(fnmatch.fnmatchcase(name, pat) for pat in ("test_*", "*_test.*", "*.test.*")))


def added_test_lines(previous, proposed):
    if previous == proposed:
        return ()
    if proposed is None or proposed[1] != "blob":
        raise GateError("test contents unavailable")
    if previous is None or previous[1] != "blob":
        return git_bytes("cat-file", "blob", proposed[2]).split(b"\n")
    # Compare immutable blob objects. PR attributes, textconv and external
    # diff programs cannot conceal new text. Headers are outside the hunk.
    patch = git_bytes("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--text",
                      "--unified=0", previous[2], proposed[2], "--")
    hunk = False
    additions = []
    for line in patch.split(b"\n"):
        if line.startswith(b"@@ "):
            hunk = True
        elif hunk and line.startswith(b"+"):
            additions.append(line[1:])
    return additions


def retain_tests(base, head, changes):
    touched = [(old, new) for _, old, new in changes if test_path(old) or test_path(new)]
    if not touched:
        return
    ancestor = pr_merge_base(base, head)
    before = control_entries(ancestor, [old for old, _ in touched if old])
    after = control_entries(head, [new for _, new in touched if new])
    for old, new in touched:
        if test_path(old) and not test_path(new):
            raise ValueError("deleted test path: " + old)
        previous_test = before.get(old) if test_path(old) else None
        if any(TEST_SKIP_MARKER.search(line) for line in added_test_lines(previous_test, after.get(new))):
            raise ValueError("added skip marker in " + new)


def control_checks(base, head, head_ref, same_repo, changes, *, get_rules=None):
    findings = []
    is_kit = False
    try:
        proposed = lock_document(head, verify_tree=True)
        state, detail = (("ABSENT", "no adopter lock; optional through M3") if proposed is None
                         else ("PASS", "proposed lock matches Git modes, types, blobs and engine release digests"))
        findings.append(("LOCK_INTEGRITY", state, detail))
        if kit_ref(head_ref, same_repo):
            is_kit = matches_kit(base, head_ref, changes, proposed)
    except ValueError as exc:
        if not findings:
            findings.append(("LOCK_INTEGRITY", "FAIL", str(exc)))
    except (RuntimeError, OSError):
        if not findings:
            findings.append(("LOCK_INTEGRITY", "UNCHECKABLE", "unable to inspect immutable Git evidence"))
    try:
        protected, owner_path, entry = owner_controls(base)
        changed = sorted(changed_names(changes) & protected)
        if is_kit:
            verify_control_owners(base, owner_path, entry, protected, get_rules)
            detail = ("effective current-revision code-owner rule and base coverage observed; "
                      "actual independent approval and bypass eligibility remain unverified")
        elif changed:
            raise ValueError("ordinary PR changes protected control: " + changed[0])
        else:
            detail = "no protected control changed"
        findings.append(("PROTECTED_PATHS", "PASS", detail))
    except ValueError as exc:
        findings.append(("PROTECTED_PATHS", "FAIL", str(exc)))
    except (RuntimeError, OSError) as exc:
        findings.append(("PROTECTED_PATHS", "UNCHECKABLE", str(exc) if isinstance(exc, GateError)
                         else "effective owner evidence unavailable"))
    if is_kit:
        findings.append(("TEST_RETENTION", "SKIP", "kit-upgrade disposition"))
    else:
        try:
            retain_tests(base, head, changes)
            findings.append(("TEST_RETENTION", "PASS", "no test deletion or added skip marker; "
                             "reviewers assess other test edits"))
        except ValueError as exc:
            findings.append(("TEST_RETENTION", "FAIL", str(exc)))
        except (RuntimeError, OSError):
            findings.append(("TEST_RETENTION", "UNCHECKABLE", "test diff unreadable or exceeds bound"))
    return is_kit, findings




def branch_rules(repo, base):
    errors = api(repo, "codeowners/errors?ref=" + base[0])
    require(isinstance(errors, dict) and errors.get("errors") == [],
            "CODEOWNERS validation unavailable or contains errors")
    return api(repo, "rules/branches/" + quote(base[1], safe="") + "?per_page=100", pages=True)


def run(args):
    os.chdir(args.root)
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    repo, pr = invocation()
    number, base, head = pr[:3]
    same_repo = base[2:] == head[2:]
    head_ref = "refs/heads/" + head[1]
    candidate = same_repo and re.fullmatch(r"refs/heads/kit/sha256-[a-f0-9]{64}", head_ref)
    if args.command == "classify" and not candidate:
        print("ORDINARY")
        return 0
    require(git_bytes("rev-parse", "--verify", "HEAD").strip() == base[0].encode(),
            "checkout is not the immutable event base")
    shallow = git_bytes("rev-parse", "--is-shallow-repository").strip()
    require(shallow in (b"true", b"false"), "cannot determine Git history depth")
    if args.fetch:
        try:
            require(shallow == b"false", "shallow repository")
            git_bytes("cat-file", "-e", head[0] + "^{commit}")
        except GateError:
            fetch_pr(repo, number, base[0], head[0])
    require(git_bytes("rev-parse", "--is-shallow-repository").strip() == b"false",
            "full history required for PR diff")
    changes = changed_paths(base[0], head[0])
    if args.command == "classify":
        kit = classify_kit(base[0], head[0], head_ref, same_repo, changes)
        require(pr_snapshot(api(repo, f"pulls/{number}")) == pr, "PR changed during classification")
        print("KIT_UPGRADE" if kit else "ORDINARY")
        return 0

    kit, controls = control_checks(base[0], head[0], head_ref, same_repo, changes,
                                   get_rules=lambda: branch_rules(repo, base))
    disposition, rows, task = task_checks(repo, pr, changes, kit)
    rows.extend(controls)
    if task:
        try:
            stable_task = task_snapshot(repo, task[0]) == task[1]
        except (GateError, OSError):
            stable_task = False
        if not stable_task:
            rows[:2] = [(code, "UNCHECKABLE", "linked Task changed or readback unavailable")
                        for code in ("CONTRACT_LINKAGE", "DIFF_OWNS")]
    require(pr_snapshot(api(repo, f"pulls/{number}")) == pr, "PR changed during gate checks")
    print("DISPOSITION", disposition)
    for code, status, detail in rows:
        print(code, status, detail)
    if any(status == "FAIL" for _, status, _ in rows):
        return 1
    return 2 if any(status == "UNCHECKABLE" for _, status, _ in rows) else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "classify"))
    parser.add_argument("--root", default=".")
    parser.add_argument("--fetch", action="store_true", help="fetch missing PR history from the base repository")
    try:
        return run(parser.parse_args())
    except (OSError, UnicodeError, KeyError, subprocess.TimeoutExpired, GateError) as exc:
        detail = str(exc) if isinstance(exc, GateError) else "required evidence unavailable"
        print("GATE UNCHECKABLE", detail, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
