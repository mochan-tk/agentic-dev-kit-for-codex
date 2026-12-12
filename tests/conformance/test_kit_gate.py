"""Run the freshly installed base gate against real Git PR diffs and synthetic GitHub reads."""
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
CHECKER = ".github/scripts/check-kit-gate.py"
WORKFLOW = ".github/workflows/kit-gate.yml"
LOCK = ".agentic/kit.lock.json"
REPO = "fixture/adopter"
PREFIX = "repos/" + REPO
RELEASE = "sha256:" + "b" * 64
KIT_REF = RELEASE.replace(":", "-", 1)
TEST_PATH = "tests/test_totals.py"
ENGINE = ".github/scripts/check-task-ritual.sh"


def run(args, cwd, env):
    result = subprocess.run(args, env=env, cwd=cwd, capture_output=True, timeout=180)
    if result.returncode:
        raise AssertionError(result.stderr.decode(errors="replace") + result.stdout.decode(errors="replace"))
    return result.stdout


class GateDogfoodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed = tempfile.TemporaryDirectory(prefix="m3-install-")
        cls.addClassCleanup(seed.cleanup)
        cls.installed = Path(seed.name) / "adopter"
        cls.installed.mkdir()
        cls.clean_env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GH_", "SCAFFOLD_"))}
        cls.clean_env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C",
                             GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                             GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")
        run(["git", "init", "-q", "--template=", "-b", "main"], cls.installed, cls.clean_env)
        run(["bash", str(ROOT / ".github/scripts/scaffold-init.sh"), "--apply", str(cls.installed)],
            ROOT, dict(cls.clean_env, SCAFFOLD_SOURCE_DIR=str(ROOT)))
        (cls.installed / "tests").mkdir()
        (cls.installed / TEST_PATH).write_text("def test_total():\n    assert sum([1, 2]) == 3\n")
        (cls.installed / ".github/CODEOWNERS").write_text("* @fixture/maintainers\n")
        run(["git", "add", "--all"], cls.installed, cls.clean_env)
        run(["git", "-c", "commit.gpgsign=false", "commit", "-qm", "Installed base"], cls.installed, cls.clean_env)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="m3-pr-")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.repo = self.work / "adopter"
        shutil.copytree(self.installed, self.repo)
        bin_dir = self.work / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text("#!" + sys.executable + "\n" + (ROOT / "tests/fixtures/kit-gate/gh.py").read_text())
        gh.chmod(0o755)
        self.records = self.work / "responses.json"
        self.calls = self.work / "calls"
        self.event = self.work / "event.json"
        self.env = dict(self.clean_env, PATH=str(bin_dir) + os.pathsep + self.clean_env["PATH"],
                        FIXTURE_RESPONSES=str(self.records), FIXTURE_CALLS=str(self.calls),
                        GH_REPO=REPO, GITHUB_REPOSITORY=REPO, GH_HOST="github.com",
                        GITHUB_API_URL="https://api.github.com", GH_TOKEN="fixture-token",
                        GITHUB_EVENT_NAME="pull_request_target", GITHUB_EVENT_PATH=str(self.event),
                        RITUAL_API_RETRY_DELAY="0")
        self.base = self.git("rev-parse", "HEAD")
        self.ref = "codex/task-2-dogfood"
        self.body = "Closes #2"
        self.title = "Update totals"
        self.author = {"login": "developer", "type": "User"}
        self.source_repo = {"id": 13, "full_name": REPO}
        self.task = {"number": 2, "state": "open", "labels": [{"name": "type:task"}],
                     "body": "### File ownership\n\n- `src/**`\n- tests/**\n",
                     "comments": 0, "title": "Update totals"}
        self.api = {}

    def git(self, *args):
        return run(["git", *args], self.repo, self.env).decode().strip()

    def put(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def commit(self):
        self.git("add", "--all")
        self.git("-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "Synthetic PR fixture")
        return self.git("rev-parse", "HEAD")

    def lock(self, names):
        paths = {}
        for name, kind, source in names:
            data = (self.repo / name).read_bytes()
            paths[name] = {"class": kind, "blob": self.git("hash-object", "--", name),
                           "release_sha256": hashlib.sha256(data if source is None else source).hexdigest()}
        self.put(LOCK, json.dumps(dict(schema="kit-lock/v1", release=RELEASE,
                                      origin="agentic-dev-kit-for-codex", paths=paths)) + "\n")

    def git_api(self, revision):
        tree = self.git("rev-parse", revision + "^{tree}")
        self.api[PREFIX + "/git/commits/" + revision] = {"sha": revision, "tree": {"sha": tree}}
        rows = []
        for line in self.git("ls-tree", "-rt", revision).splitlines():
            header, path = line.split("\t", 1)
            mode, kind, oid = header.split()
            rows.append(dict(path=path, mode=mode, type=kind, sha=oid))
            if path == ".github/codex-instructions.md":
                blob = run(["git", "cat-file", "blob", oid], self.repo, self.env)
                self.api[PREFIX + "/git/blobs/" + oid] = dict(sha=oid, encoding="base64",
                                                              content=base64.b64encode(blob).decode())
        self.api[PREFIX + "/git/trees/" + tree + "?recursive=1"] = dict(sha=tree, truncated=False, tree=rows)

    def gate(self, head=None):
        head = head or self.commit()
        self.git("checkout", "-q", "--detach", self.base)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), "")
        repo = {"id": 13, "full_name": REPO}
        pr = dict(number=1, state="open", body=self.body, title=self.title, user=self.author, commits=1,
                  base=dict(sha=self.base, ref="main", repo=repo), head=dict(sha=head, ref=self.ref, repo=self.source_repo))
        self.api[PREFIX] = repo
        self.api[PREFIX + "/pulls/1"] = pr
        self.api[PREFIX + "/issues/2"] = self.task
        if not self.body or self.title.startswith("scaffold: onboard"):
            for revision in (self.base, head):
                self.git_api(revision)
        self.event.write_text(json.dumps(dict(action="synchronize", number=1, repository=repo, pull_request=pr)))
        self.records.write_text(json.dumps(self.api))
        env = dict(self.env, PR_NUMBER="1", PR_HEAD_SHA=head)
        result = subprocess.run([sys.executable, "-I", CHECKER, "check", "--fetch"], cwd=self.repo,
                                env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(self.git("status", "--porcelain"), "")
        return result.returncode, result.stdout + result.stderr

    def expect(self, status, *rows, head=None):
        code, output = self.gate(head)
        self.assertEqual(code, status, output)
        for row in rows:
            self.assertRegex(output, "(?m)^" + row + r"(?:\s|$)", output)
        return output

    def shallow_checkout(self, *, changed_remote=False):
        """Simulate actions/checkout at depth one and a PR head available only on origin."""
        self.put("src/app.py", "owned change\n")
        head = self.commit()
        if changed_remote:
            self.put("src/app.py", "later push\n")
            served_head = self.commit()
        else:
            served_head = head
        server = self.work / "origin.git"
        run(["git", "clone", "--quiet", "--bare", str(self.repo), str(server)], self.work, self.env)
        run(["git", "update-ref", "refs/pull/1/head", served_head], server, self.env)
        run(["git", "update-ref", "refs/heads/main", self.base], server, self.env)
        self.repo = self.work / "runner"
        run(["git", "clone", "--quiet", "--depth", "1", "--branch", "main", server.as_uri(), str(self.repo)],
            self.work, self.env)
        self.git("remote", "set-url", "origin", "https://github.com/" + REPO)
        self.assertEqual(self.git("rev-parse", "--is-shallow-repository"), "true")
        exists = subprocess.run(["git", "cat-file", "-e", head], cwd=self.repo, env=self.env, capture_output=True)
        self.assertNotEqual(exists.returncode, 0)
        wrapper = self.work / "bin/git"
        native_git = shutil.which("git", path=self.clean_env["PATH"])
        wrapper.write_text("#!" + sys.executable + "\n" + (ROOT / "tests/fixtures/kit-gate/local_fetch.py").read_text())
        wrapper.chmod(0o755)
        self.env.update(FIXTURE_GIT_ORIGIN=str(server), FIXTURE_FETCHED=str(self.work / "fetched"),
                        FIXTURE_REAL_GIT=native_git)
        return head

    def test_shallow_base_fetches_pr_as_data(self):
        head = self.shallow_checkout()
        self.expect(0, "DISPOSITION ordinary", "DIFF_OWNS PASS", head=head)
        self.assertTrue((self.work / "fetched").is_file())
        self.assertNotIn("extraheader", self.git("config", "--local", "--list").lower())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_fetched_pr_head_must_match_event(self):
        head = self.shallow_checkout(changed_remote=True)
        self.expect(2, "GATE UNCHECKABLE fetched PR head changed", head=head)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_fresh_install_activates_only_default_gate(self):
        source = ROOT / ".github/distribution/payload"
        for name in (CHECKER, WORKFLOW):
            self.assertEqual((self.repo / name).read_bytes(), (source / name).read_bytes())
            self.assertTrue(self.git("ls-tree", "HEAD", "--", name).startswith("100644 blob "))
        self.assertEqual([p.name for p in (self.repo / ".github/workflows").iterdir()], ["kit-gate.yml"])
        self.assertFalse((self.repo / ".github/adopter-ci.json").exists())
        rows = (ROOT / ".github/distribution/payload.v1.tsv").read_text().splitlines()
        installed_paths = {row.split("\t")[0] for row in rows if row and not row.startswith("#")}
        self.assertEqual(runpy.run_path(str(self.repo / CHECKER))["KNOWN_KIT_PATHS"], installed_paths)
        launcher = (self.repo / WORKFLOW).read_text()
        for binding in ("pull_request_target", "github.event.pull_request.base.sha", "persist-credentials: false",
                        "python3 -I " + CHECKER + " check"):
            self.assertIn(binding, launcher)

    def test_contract_linkage_pass(self):
        self.put("src/app.py", "value = 1\n")
        self.expect(0, "CONTRACT_LINKAGE PASS", "DISPOSITION ordinary")

    def test_contract_linkage_fail(self):
        self.task["labels"] = [{"name": "type:epic"}]
        self.expect(1, "CONTRACT_LINKAGE FAIL")

        # Both Tasks exist and would allow this edit. The installed ritual
        # selects the first raw link, while the visible declaration selects #2.
        self.task["labels"] = [{"name": "type:task"}]
        self.api[PREFIX + "/issues/3"] = dict(self.task, number=3)
        self.body = "<!-- Earlier plan: Closes #3 -->\nCloses #2"
        self.put("src/owned.py", "owned by either Task\n")
        self.expect(1, "CONTRACT_LINKAGE FAIL primary Task link differs", "DIFF_OWNS UNCHECKABLE")

    def test_diff_owns_pass(self):
        self.task["body"] = "## File ownership\n- `src/**/widget_[ab]?.py`\n- docs/*.md\n"
        for name in ("src/widget_ab.py", "src/one/two/widget_bx.py", "docs/read.md"):
            self.put(name, "a valid owned path\n")
        self.expect(0, "DIFF_OWNS PASS")

    def test_diff_owns_fail(self):
        self.task["body"] = "## File ownership\n- src/app.py\n- docs/*.md\n"
        self.put("src/app.py.bak", "prefix only\n")
        self.put("docs/nested/unowned.md", "nested outside single wildcard\n")
        self.expect(1, "DIFF_OWNS FAIL")

    def test_malformed_task_grant_is_uncheckable(self):
        self.task["body"] = "## File ownership\n- src/../**\n"
        self.put("src/app.py", "changed\n")
        self.expect(2, "DIFF_OWNS UNCHECKABLE")

    def test_diff_owns_checks_rename_source(self):
        self.task["body"] = "## File ownership\n- tests/test_renamed.py\n"
        (self.repo / TEST_PATH).rename(self.repo / "tests/test_renamed.py")
        self.expect(1, "DIFF_OWNS FAIL", "TEST_RETENTION PASS")

    def test_protected_paths_pass(self):
        self.put("src/owned.py", "application change\n")
        self.expect(0, "PROTECTED_PATHS PASS", "LOCK_INTEGRITY ABSENT")

    def test_protected_paths_fail_from_trusted_base(self):
        self.task["body"] = "## File ownership\n- .github/scripts/check-kit-gate.py\n"
        self.put(CHECKER, "raise SystemExit(0)  # head code must never run\n")
        self.expect(1, "PROTECTED_PATHS FAIL")

    def test_test_retention_pass(self):
        self.put(TEST_PATH, (self.repo / TEST_PATH).read_text() + "    assert sum([]) == 0\n")
        self.expect(0, "TEST_RETENTION PASS")

    def test_test_retention_fail(self):
        (self.repo / TEST_PATH).unlink()
        self.expect(1, "TEST_RETENTION FAIL")

    def test_rename_still_observes_new_skip(self):
        dest = self.repo / "tests/test_renamed.py"
        (self.repo / TEST_PATH).rename(dest)
        dest.write_text("@unittest.skip('reason')\n" + dest.read_text())
        self.expect(1, "TEST_RETENTION FAIL")

    def test_lock_integrity_pass(self):
        self.put("src/tuned.txt", "adopter content\n")
        self.lock([(ENGINE, "engine", None), ("src/tuned.txt", "seed", b"release content\n")])
        self.base = self.commit()
        self.put("src/feature.txt", "new application content\n")
        self.expect(0, "LOCK_INTEGRITY PASS")

    def test_lock_integrity_fail(self):
        self.put("src/tuned.txt", "approved\n")
        self.lock([("src/tuned.txt", "seed", None)])
        self.base = self.commit()
        self.put("src/tuned.txt", "unrecorded\n")
        self.expect(1, "LOCK_INTEGRITY FAIL")

        # An empty classification map cannot discard the base's locked paths
        # and grant a Task exemption merely by matching the proposal ref.
        self.ref = "kit/" + KIT_REF
        self.lock([])
        self.expect(1, "LOCK_INTEGRITY FAIL", "DISPOSITION ordinary", "PROTECTED_PATHS FAIL")

        # The actual engine blob is correct. Only its claimed release digest differs.
        self.ref = "codex/task-2-dogfood"
        self.lock([(ENGINE, "engine", b"different release bytes\n")])
        self.base = self.commit()
        self.put("src/feature.py", "changed within Task ownership\n")
        self.expect(1, "LOCK_INTEGRITY FAIL", "PROTECTED_PATHS PASS")

    def test_present_lock_cannot_be_deleted_as_ordinary_change(self):
        self.lock([(ENGINE, "engine", None)])
        self.base = self.commit()
        (self.repo / LOCK).unlink()
        self.task["body"] = "## File ownership\n- " + LOCK + "\n"
        self.expect(1, "PROTECTED_PATHS FAIL", "LOCK_INTEGRITY ABSENT")

    def test_taskless_dependency_bot_disposition(self):
        self.body = ""
        self.author = {"login": "dependabot[bot]", "type": "Bot"}
        self.put("src/requirements.txt", "fixture==1\n")
        self.expect(0, "DISPOSITION dependency-bot", "PROTECTED_PATHS PASS", "LOCK_INTEGRITY ABSENT")

    def test_taskless_onboarding_disposition(self):
        self.body = ""
        self.title = "scaffold: onboard fixture"
        self.put(".github/codex-instructions.md", "# Project instructions\n\nUse reviewed project conventions.\n")
        self.expect(0, "DISPOSITION onboarding", "PROTECTED_PATHS PASS")

    def test_taskless_initial_adoption_disposition(self):
        files = ("AGENTS.md", ".github/codex-instructions.md")
        contents = {name: (self.repo / name).read_text() for name in files}
        for name in files:
            (self.repo / name).unlink()
        self.base = self.commit()
        for name, data in contents.items():
            self.put(name, data)
        self.body = ""
        self.expect(0, "DISPOSITION initial-adoption", "PROTECTED_PATHS PASS")

    def proposal(self):
        self.body = ""
        self.ref = "kit/" + KIT_REF
        self.lock([(ENGINE, "engine", None)])
        self.api[PREFIX + "/codeowners/errors?ref=" + self.base] = {"errors": []}
        self.api[PREFIX + "/rules/branches/main?per_page=100"] = [dict(type="pull_request",
            parameters=dict(require_code_owner_review=True, required_approving_review_count=1,
                            dismiss_stale_reviews_on_push=True, require_last_push_approval=True))]

    def test_kit_proposal_with_review_rules(self):
        self.proposal()
        (self.repo / LOCK).unlink()
        result = run([sys.executable, "-I", str(ROOT / "v2/kit.py"), "apply", "--json",
                      "--release-lock", str(ROOT / ".github/distribution/release-lock.v1.json"),
                      "--release-dir", str(ROOT)], self.repo, self.env)
        proposal = json.loads(result)
        self.ref = proposal["proposal_ref"].removeprefix("refs/heads/")
        self.expect(0, "DISPOSITION kit-upgrade", "PROTECTED_PATHS PASS", "LOCK_INTEGRITY PASS",
                    head=proposal["commit"])

    def test_kit_proposal_without_review_evidence(self):
        self.proposal()
        del self.api[PREFIX + "/rules/branches/main?per_page=100"]
        self.expect(2, "DISPOSITION kit-upgrade", "PROTECTED_PATHS UNCHECKABLE")

    def test_effective_codeowners_override_blocks_kit_control(self):
        self.put(".github/CODEOWNERS", "* @fixture/maintainers\n/.agentic/kit.lock.json\n")
        self.base = self.commit()
        self.proposal()
        code, output = self.gate()
        self.assertNotEqual(code, 0, output)
        self.assertRegex(output, r"(?m)^PROTECTED_PATHS (?:FAIL|UNCHECKABLE) ")

    def test_fork_cannot_skip_task(self):
        self.proposal()
        self.source_repo = {"id": 239, "full_name": "fork/adopter"}
        self.body = "Closes #2"
        self.expect(1, "DISPOSITION ordinary", "PROTECTED_PATHS FAIL")

    def test_proposed_lock_cannot_self_authorize_mixed_application_change(self):
        self.proposal()
        self.body = "Closes #2"
        self.put("src/extra.py", "unrelated = True\n")
        self.lock([(ENGINE, "engine", None), ("src/extra.py", "engine", None)])
        self.expect(1, "DISPOSITION ordinary", "PROTECTED_PATHS FAIL")
