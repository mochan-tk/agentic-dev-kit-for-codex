#!/usr/bin/env python3
"""Offline product export, regression fixture, navigation and CI validation."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

# Source-repository checks share generated release seals. Standalone entrypoints
# retain their embedded pins, verified separately by the product checker.
_lock_spec = importlib.util.spec_from_file_location(
    "release_lock", Path(__file__).with_name("release-lock.py"))
release_lock = importlib.util.module_from_spec(_lock_spec)
_lock_spec.loader.exec_module(release_lock)
RELEASE_DIGESTS = release_lock.load(Path(__file__).resolve().parents[2])

import tempfile
import time

EXPORT = ".github/distribution/export-provenance.v1.json"
HISTORY = "tests/fixtures/history/manifest.json"
PAYLOAD = ".github/distribution/payload"
SOURCE = "mochan-tk/agentic-dev-kit-for-codex-pre"
SOURCE_COMMIT = "609362b327a4362b5f5eadcf5f8bdc8935948b98"
SOURCE_TREE = "bf38214c82484a5edb47d467a4be951f9c53bea6"
# Reviewed public records; an intentional product change updates these bindings.
EXPORT_SHA256 = "fc48db9474c8cd1a8320805a0c61afe60cd831f3291e3b984315925cf533d4b8"
HISTORY_SHA256 = "d1adafd9d9b91a8ac82648013cb3d720ef5fd85d79e156b4c808f66ddd9f7dd3"
# One documentation-only current adaptation; no general export exemption.
ADOPTION_README_EXPORT = {
    "path": ".github/distribution/payload/README.md",
    "mode": "100644",
    "source_blob": "45f522d80380d130d2894606fa41fa19dada2f3a",
    "sha256": "48fb7e3655acaf651a62ddb801e0a8586b2f991a262c6f633338e3d5a86d726b",
}
ADOPTION_README_SHA256 = RELEASE_DIGESTS['.github/distribution/payload/README.md']
# This single reviewed fixture adaptation has separate current-target evidence.
# The immutable export still describes its original bytes, not the adapted file.
CONNECTOR_FIXTURE_PATH = "tests/conformance/test_connector_validation.py"
CONNECTOR_FIXTURE_EXPORT = {
    "path": CONNECTOR_FIXTURE_PATH,
    "mode": "100644",
    "source_blob": "6b1cd8446b382c37157903fbdb0ffbd2556443db",
    "sha256": "3e03f1436d33fec448b23b3cc51b1a354c7f91cbdc3b5bf9f9a4f99c34ddd778",
}
CONNECTOR_FIXTURE_ADAPTATION = {
    "path": "tests/conformance/test_connector_validation.py",
    "export_source_repository": "mochan-tk/agentic-dev-kit-for-codex-pre",
    "export_source_commit": "609362b327a4362b5f5eadcf5f8bdc8935948b98",
    "export_source_blob": "6b1cd8446b382c37157903fbdb0ffbd2556443db",
    "export_sha256": "3e03f1436d33fec448b23b3cc51b1a354c7f91cbdc3b5bf9f9a4f99c34ddd778",
    "export_mode": "100644",
    "target_blob": RELEASE_DIGESTS['connector-fixture-blob'],
    "target_sha256": RELEASE_DIGESTS['tests/conformance/test_connector_validation.py'],
    "target_mode": "100644",
    "scope": "copy-required-update-and-workflow-inputs-and-assert-complete-fixture"
}
TEST_MODULES = (
    "test_kit_gate.py",
    "test_release_lock.py",
    "test_prerequisites.py",
    "test_spec_handoff.py",
    "test_maintainer_map.py",
    "test_installed_preflight.py",
    "test_roadmap_preflight.py",
    "test_chat_tree.py",
    "test_adoption_evidence.py",
    "test_public_examples.py",
    "test_evaluation_fixtures.py",
    "test_evaluation_result.py",
    "test_interaction_fixtures.py",
    "test_code_change_fixtures.py",
    "test_adopter_ci.py", "test_ci_toolchain.py", "test_companion_access.py", "test_connector_validation.py", "test_installer.py",
    "test_installer_bootstrap.py", "test_installer_sets.py", "test_installer_feedback.py", "test_feedback_delivery.py", "test_installer_update.py", "test_product.py", "test_ongoing_improvement.py",
    "test_source_first_governance.py", "test_source_first_procedures.py", "test_workflow_parity.py", "test_frontier_cache.py", "test_final_boundary.py", "test_pr_monitor.py",
)
# Exact current adaptations; the original export seal is never rewritten.
WORKFLOW_EXPORT_DIGESTS = {
    ".github/distribution/payload/.github/docs/agreements/retro-log.md": RELEASE_DIGESTS['.github/distribution/payload/.github/docs/agreements/retro-log.md'],
    ".github/distribution/payload/.agents/skills/retro/SKILL.md": RELEASE_DIGESTS['.github/distribution/payload/.agents/skills/retro/SKILL.md'],
    ".github/distribution/payload/.github/ISSUE_TEMPLATE/ai-task.yml": RELEASE_DIGESTS['.github/distribution/payload/.github/ISSUE_TEMPLATE/ai-task.yml'],
    ".github/distribution/payload/.agents/skills/plan-management/templates/task-body.md": RELEASE_DIGESTS['.github/distribution/payload/.agents/skills/plan-management/templates/task-body.md'],
    ".github/distribution/payload/.github/PULL_REQUEST_TEMPLATE.md": RELEASE_DIGESTS['.github/distribution/payload/.github/PULL_REQUEST_TEMPLATE.md'],
    ".github/distribution/payload/.agents/skills/verification/SKILL.md": RELEASE_DIGESTS['.github/distribution/payload/.agents/skills/verification/SKILL.md'],
    ".github/distribution/payload.v1.tsv": RELEASE_DIGESTS['.github/distribution/payload.v1.tsv'],
    ".github/distribution/payload/.agents/skills/plan-management/SKILL.md": RELEASE_DIGESTS['.github/distribution/payload/.agents/skills/plan-management/SKILL.md'],
    ".github/distribution/payload/.agents/skills/project-onboarding/SKILL.md": RELEASE_DIGESTS['.github/distribution/payload/.agents/skills/project-onboarding/SKILL.md'],
    ".github/distribution/payload/.agents/skills/session-orchestration/SKILL.md": RELEASE_DIGESTS['.github/distribution/payload/.agents/skills/session-orchestration/SKILL.md'],
    ".github/distribution/payload/.github/codex-instructions.md": RELEASE_DIGESTS['.github/distribution/payload/.github/codex-instructions.md'],
    ".github/distribution/payload/.github/scripts/check-task-ritual.sh": RELEASE_DIGESTS['.github/distribution/payload/.github/scripts/check-task-ritual.sh'],
    ".github/distribution/payload/.github/scripts/setup-project.sh": RELEASE_DIGESTS['.github/distribution/payload/.github/scripts/setup-project.sh'],
    ".github/distribution/payload/.github/scripts/setup-ruleset.sh": RELEASE_DIGESTS['.github/distribution/payload/.github/scripts/setup-ruleset.sh'],
    ".github/scripts/governance-status.sh": RELEASE_DIGESTS['.github/scripts/governance-status.sh'],
    "tests/conformance/test_source_first_governance.py": RELEASE_DIGESTS['tests/conformance/test_source_first_governance.py']
}
FRONTIER_EXPORT_PATH = PAYLOAD + "/.agents/skills/plan-management/scripts/frontier.sh"
FRONTIER_EXPORT_SHA256 = RELEASE_DIGESTS['.github/distribution/payload/.agents/skills/plan-management/scripts/frontier.sh']
BOUNDARY_EXPORT_DIGESTS = {
    ".github/scripts/scaffold-init.sh": RELEASE_DIGESTS['.github/scripts/scaffold-init.sh'],
    ".github/scripts/scaffold-install.sh": RELEASE_DIGESTS['.github/scripts/scaffold-install.sh']
}
FINAL_EXPORT_DIGESTS = {
    ".github/distribution/payload/.github/scripts/tuning-status.sh": RELEASE_DIGESTS['.github/distribution/payload/.github/scripts/tuning-status.sh']
}
CURRENT_RECEIPTS = {
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/12#issuecomment-5788166242",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/16#issuecomment-5781753917",
}
PILOT_REPORT = "docs/evaluation-results/ec05-ec06-pilot-20261007.md"
PILOT_RECEIPTS = {
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/43#issuecomment-6038180097",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/43#issuecomment-6038244192",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/43#issuecomment-6038530318",
}
EC02_REPORT = "docs/evaluation-results/ec02-pilot-20261008.md"
EC02_RECEIPTS = {
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/50#issuecomment-6050705018",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/50#issuecomment-6050715762",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/50#issuecomment-6050728607",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/50#issuecomment-6050762273",
}
EC04_REPORT = "docs/evaluation-results/ec04-checkpoint-pilot-20261009.md"
EC04_RECEIPTS = {
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/53#issuecomment-6069266306",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/53#issuecomment-6069369140",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/53#issuecomment-6069407447",
    "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/53#issuecomment-6069497243",
}
PUBLIC_DOCS = (
    "README.md", "AGENTS.md", "CONTRIBUTING.md", "docs/product-scope.md",
    "docs/provenance.md", "docs/known-limitations.md", "docs/evidence-status.md",
    "docs/worked-example.md", "docs/evaluation-cases.md",
    PILOT_REPORT, EC02_REPORT, EC04_REPORT, "docs/evaluation-observation-preflight.md",
    "docs/evaluation-result-record.md",
    "docs/evaluation-fixtures/README.md",
    "docs/evaluation-fixtures/interaction.md",
    "docs/evaluation-fixtures/code-change.md",
    "docs/distribution/source-first-installer.md", ".github/PULL_REQUEST_TEMPLATE.md",
    "docs/distribution/companion-checks.md",
    "docs/distribution/chat-tree.md",
    "docs/distribution/adopter-ci.md",
    "docs/distribution/ongoing-improvement.md", "docs/distribution/feedback.md", "docs/parity-status.md", "docs/distribution/pr-monitor.md",
)
FEEDBACK_RECORD = ".github/distribution/feedback-delivery.v1.json"
FEEDBACK_RECORD_SHA256 = RELEASE_DIGESTS['.github/distribution/feedback-delivery.v1.json']
FEEDBACK_GUIDE = "docs/distribution/feedback.md"
FEEDBACK_BLOCK_SHA256 = RELEASE_DIGESTS['feedback-block']
FEEDBACK_EXPORT_DIGESTS = {
    ".github/scripts/scaffold-init.ps1": RELEASE_DIGESTS['.github/scripts/scaffold-init.ps1']
}
FEEDBACK_TARGET_DIGESTS = {
    ".github/ISSUE_TEMPLATE/feedback.yml": RELEASE_DIGESTS['.github/ISSUE_TEMPLATE/feedback.yml'],
    ".github/scripts/feedback-lib.sh": RELEASE_DIGESTS['.github/scripts/feedback-lib.sh'],
    ".github/scripts/report-installer-failure.sh": RELEASE_DIGESTS['.github/scripts/report-installer-failure.sh'],
    ".github/scripts/scaffold-init.ps1": RELEASE_DIGESTS['.github/scripts/scaffold-init.ps1'],
    ".github/scripts/scaffold-init.sh": RELEASE_DIGESTS['.github/scripts/scaffold-init.sh'],
    "docs/distribution/feedback.md": RELEASE_DIGESTS['docs/distribution/feedback.md'],
    "tests/conformance/test_feedback_delivery.py": RELEASE_DIGESTS['tests/conformance/test_feedback_delivery.py']
}
FEEDBACK_CONTRACT = {
    "schema": "feedback-delivery-provenance/v1",
    "source_repository": "mochan-tk/agentic-dev-kit-for-copilot",
    "source_commit": "446071c76f14f5fbda37a0eef1b6eafa0a3ab897",
    "source_files": {
        ".github/ISSUE_TEMPLATE/feedback.yml": "7b2ff47f4ec7e99cd42c48dd083e2721fde35d79",
        ".github/scripts/feedback-lib.sh": "b09747ae0bc8ffa2183fec48b578b97cdb45c67b",
        ".github/scripts/scaffold-init.sh": "7236d06b901da97c2a1a37fd4a51f6fbd89a75d1",
    },
    "product_base": "5ce4585fd9d52842423942fc64713fcd8748b47c",
    "product_base_tree": "f420886974d37cb20c6e2f749ea5bb67e62bec55",
    "scope": "public-form-pinned-two-file-reporter-manual-failure-handoff-no-payload-change",
    "sender": "accepted-unchanged-eight-fields-default-draft-explicit-send-original-stdin-stderr-TTY-exact-y-Y-once-no-retry",
    "form": "manual-public-text-required-confirmation-no-logs-private-identifiers-markers-or-automatic-labels",
    "handoff": "fixed-guide-form-links-only-no-reporting-network-collection-prompt-or-submission-original-status-cleanup",
    "evidence": "actual-published-block-real-bash-PTY-disposable-files-synthetic-HTTP-GitHub-PowerShell-host-when-available",
    "limits": "manual-not-automatic-source-hook-no-live-feedback-receiver-schedule-native-Windows-E01-runtime-or-release-claim",
}
ADOPTER_RECORD = ".github/distribution/adopter-ci.v1.json"
ADOPTER_RECORD_SHA256 = RELEASE_DIGESTS['.github/distribution/adopter-ci.v1.json']
IMPROVEMENT_RECORD = ".github/distribution/ongoing-improvement.v1.json"
IMPROVEMENT_RECORD_SHA256 = RELEASE_DIGESTS['.github/distribution/ongoing-improvement.v1.json']
MONITOR_RECORD = ".github/distribution/pr-monitor.v1.json"
MONITOR_RECORD_SHA256 = RELEASE_DIGESTS['.github/distribution/pr-monitor.v1.json']
MONITOR_TARGETS = tuple(sorted((".github/scripts/pr-monitor.py", "README.md",
                               "docs/distribution/pr-monitor.md", "tests/conformance/test_pr_monitor.py")))
# Lock-bound implementation: a provenance-only reseal leaves the lock stale.
# Intentional changes require review, regeneration and behavioral regressions.
MONITOR_SCRIPT_SHA256 = RELEASE_DIGESTS['.github/scripts/pr-monitor.py']
MONITOR_CONTRACT = {
    "schema": "pr-monitor-provenance/v1",
    "product_base": "2c2c2e79394345fb59cf581ac881654d74452b8a",
    "task": "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/21",
    "scope": "manual-source-checkout-get-only-no-payload-workflow-notification-or-model-change",
    "evidence": "actual-local-files-and-synthetic-gh-subprocesses-not-runtime-notification-or-adopter-proof",
}
IMPROVEMENT_SOURCE_FILES = {
    ".github/scripts/retro-hygiene.sh": "49df279b865f6a6f7484621158fc7c48a2b1b3cd",
    ".github/workflows/retro-hygiene.yml": "8e2db7437c1950e435c04a9210a6461651197a01",
    ".github/scripts/platform-capability-baseline.tsv": "28699a56040dc9776fe3afb22a65a2cb38f3b10d",
    ".github/scripts/tests/test-retro-hygiene.sh": "7d1a773fbd9eb689b9d7d7bf20e3900896348b33",
    ".github/workflows/adopter-feedback.yml": "66767cfbff5773e553a5753334458cbd2302e6be",
    ".github/scripts/tests/test-feedback-receiver.sh": "9b6970a397461fa1249719fab4087e8f7249ca23",
    ".github/ISSUE_TEMPLATE/feedback.yml": "7b2ff47f4ec7e99cd42c48dd083e2721fde35d79",
    ".github/docs/adopter-feedback.md": "deb4d4bf9ba4f11afd264d31f1a81449a8b80aae",
}
IMPROVEMENT_TARGETS = tuple(sorted((
    ".github/scripts/ongoing-improvement.py", ".github/scripts/retro-hygiene.sh", ".github/scripts/feedback-triage.sh",
    ".github/distribution/ongoing-improvement/platform-baseline.v1.json",
    ".github/distribution/ongoing-improvement/retro-hygiene.yml",
    ".github/distribution/ongoing-improvement/adopter-feedback.yml",
    "docs/distribution/ongoing-improvement.md", "tests/conformance/test_ongoing_improvement.py",
    "README.md", "docs/product-scope.md", "docs/known-limitations.md", "docs/provenance.md",
)))
# Lock-bound workflow digests detect provenance-only reseals. Review changes
# to authority, triggers, checkout trust, permissions and command routing.
IMPROVEMENT_TEMPLATE_DIGESTS = {
    "retro-hygiene.yml": RELEASE_DIGESTS['.github/distribution/ongoing-improvement/retro-hygiene.yml'],
    "adopter-feedback.yml": RELEASE_DIGESTS['.github/distribution/ongoing-improvement/adopter-feedback.yml'],
}
ADOPTER_SOURCE_FILES = {
    ".github/workflows/task-ritual.yml": "76b2db3c69385e7ab20eee9f8847268b7a732389",
    ".github/workflows/ci.yml": "2147dd280f8f24f748487dfb83e2084c6167b899",
    ".github/scripts/check-retarget-freshness.sh": "91347e1f82f386273d27b75a4ff23d59952b2fb5",
    ".github/scripts/governance-drift.sh": "230e08e1ad7df5f66970866eef8dc262131b0555",
    ".github/scripts/governance-controls.tsv": "ea008c9f2b497dc656051761bca25b734b80b6e3",
    ".github/scripts/tests/test-ci-event-isolation.sh": "c896594532d98b57888901e038610fc75c5993da",
    ".github/scripts/tests/test-retarget-freshness.sh": "1f2aa1430055f6cabfae07343a99025bfbbe49c5",
    ".github/scripts/tests/test-governance-drift.sh": "08e2c281d8d2458cc4200bbf558f53bdd50e3ca5",
}
ADOPTER_TARGETS = tuple(sorted((
    ".github/distribution/adopter-ci/task-ritual.yml",
    ".github/distribution/adopter-ci/check-adopter-ci.py",
    ".github/scripts/setup-adopter-ci.py", "tests/conformance/test_adopter_ci.py",
    "tests/conformance/test_product.py", "docs/distribution/adopter-ci.md",
    "README.md", "docs/product-scope.md", "docs/known-limitations.md", "docs/provenance.md",
)))
COMPANION_GUIDE = "docs/distribution/companion-checks.md"
COMPANION_REVISION = "2213860cbb16bf80d80d1c388c31bc75ae12bb7e"
GOVERNANCE_COMPANION_REVISION = "11d5a61a5ff3d7bae206f86d9e3c298923ace69e"
PUBLISHED_GOVERNANCE = "tests/fixtures/published-governance-status.sh"
# Bind only the three executable guide blocks. Prose may evolve without
# changing execution; intentional command changes need review and regressions.
COMPANION_BLOCKS = {
    "companion-governance": ("governance-status.sh", RELEASE_DIGESTS['companion-governance-block']),
    "companion-worktree": ("worktree-preflight.sh", RELEASE_DIGESTS['companion-worktree-block']),
    "companion-connectors": ("check-connectors.sh", RELEASE_DIGESTS['companion-connectors-block']),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_bytes(root, relative):
    """Read bounded regular non-executable files without following symlinks.

    Ordinary read/write permission variation is valid for Git mode 100644.
    This is a local integrity check, not isolation from a malicious writer.
    """
    root = Path(root)
    pure = PurePosixPath(relative)
    if (not relative or pure.is_absolute() or str(pure) != relative
            or ".." in pure.parts or root.is_symlink()):
        raise ValueError("unsafe path")
    path = root
    for part in pure.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("symlink")
    with path.open("rb") if stat.S_ISREG(path.lstat().st_mode) else _refuse() as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o7111
                or info.st_nlink != 1 or info.st_size > 1024 * 1024):
            raise ValueError("unsafe file")
        data = stream.read(1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    if len(data) > 1024 * 1024 or identity(info) != identity(after) or identity(info) != identity(current):
        raise ValueError("file changed")
    return data


def _refuse():
    raise ValueError("not regular")


def unique_keys(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("duplicate key")
        record[key] = value
    return record


def bound_json(root, path, expected):
    data = read_bytes(root, path)
    if digest(data) != expected:
        raise ValueError("reviewed record changed")
    return json.loads(data, object_pairs_hook=unique_keys)


def history_bytes(root, *, commit=None, path=None, blob=None):
    """Exact immutable lookup; no Git object store or network fallback."""
    manifest = bound_json(root, HISTORY, HISTORY_SHA256)
    if (blob is None) == (commit is None or path is None):
        raise ValueError("specify commit/path or blob")
    matches = [row for row in manifest["entries"] if
               (row["source_blob"] == blob if blob else
                row["source_commit"] == commit and row["source_path"] == path)]
    if len(matches) != 1:
        raise ValueError("unbound historical file")
    row = matches[0]
    data = read_bytes(root, "tests/fixtures/history/blobs/" + row["sha256"])
    git_blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if (digest(data) != row["sha256"] or git_blob != row["source_blob"]
            or row["source_repository"] != SOURCE or row["mode"] != "100644"):
        raise ValueError("historical bytes or provenance changed")
    return data


def validate_connector_fixture_adaptation(root, export_row):
    """Accept only the exact approved delta, independently of installer checks."""
    errors = []
    try:
        if export_row != CONNECTOR_FIXTURE_EXPORT:
            errors.append("connector fixture original export binding drifted")
        parity = json.loads(read_bytes(root, ".github/distribution/source-parity.v1.json"),
                            object_pairs_hook=unique_keys)
        if parity["explicit_update"]["fixture_adaptation"] != CONNECTOR_FIXTURE_ADAPTATION:
            errors.append("connector fixture current adaptation binding drifted")
        data = read_bytes(root, CONNECTOR_FIXTURE_PATH)
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if (digest(data) != CONNECTOR_FIXTURE_ADAPTATION["target_sha256"]
                or blob != CONNECTOR_FIXTURE_ADAPTATION["target_blob"]):
            errors.append("connector fixture differs from exact approved adaptation")
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError):
        errors.append("connector fixture adaptation is missing, unsafe or unbound")
    return errors


def validate_export(root):
    errors = []
    try:
        record = bound_json(root, EXPORT, EXPORT_SHA256)
        if (record["source_repository"] != SOURCE or record["source_commit"] != SOURCE_COMMIT
                or record["source_tree"] != SOURCE_TREE or record["payload_count"] != 47):
            raise ValueError("source identity")
        parity = json.loads(read_bytes(root, ".github/distribution/source-parity.v1.json"), object_pairs_hook=unique_keys)
        adaptations = parity["workflow_parity"]["export_adaptations"]
        if [row["path"] for row in adaptations] != sorted(WORKFLOW_EXPORT_DIGESTS):
            raise ValueError("workflow adaptation inventory")
        for row in record["frozen_files"]:
            if row["path"] == ADOPTION_README_EXPORT["path"]:
                if (row != ADOPTION_README_EXPORT
                        or digest(read_bytes(root, row["path"])) != ADOPTION_README_SHA256):
                    errors.append("adoption README exact original/current binding changed")
                continue
            if row["path"] == CONNECTOR_FIXTURE_PATH:
                errors.extend(validate_connector_fixture_adaptation(root, row))
                continue
            data = read_bytes(root, row["path"])
            git_blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            if row["path"] in FINAL_EXPORT_DIGESTS:
                adaptation = next(item for item in parity["final_boundary"]["export_adaptations"] if item["path"] == row["path"])
                expected = {"path": row["path"], "export": row, "target_mode": "100644",
                            "target_sha256": digest(data), "target_blob": git_blob}
                if adaptation != expected or digest(data) != FINAL_EXPORT_DIGESTS[row["path"]]:
                    errors.append("final boundary exact approved export adaptation changed: " + row["path"])
                continue
            if row["path"] in FEEDBACK_EXPORT_DIGESTS:
                delivery = bound_json(root, FEEDBACK_RECORD, FEEDBACK_RECORD_SHA256)
                adaptation = next(item for item in delivery["export_adaptations"] if item["path"] == row["path"])
                expected = {"path": row["path"], "export": row, "target_mode": "100644",
                            "target_sha256": digest(data), "target_blob": git_blob}
                if adaptation != expected or digest(data) != FEEDBACK_EXPORT_DIGESTS[row["path"]]:
                    errors.append("feedback exact approved export adaptation changed: " + row["path"])
                continue
            if row["path"] in BOUNDARY_EXPORT_DIGESTS:
                adaptation = next(item for item in parity["boundary_repair"]["export_adaptations"] if item["path"] == row["path"])
                expected = {"path": row["path"], "export": row, "target_mode": "100644",
                            "target_sha256": digest(data), "target_blob": git_blob}
                if adaptation != expected or digest(data) != BOUNDARY_EXPORT_DIGESTS[row["path"]]:
                    errors.append("boundary exact approved export adaptation changed: " + row["path"])
                continue
            if row["path"] == FRONTIER_EXPORT_PATH:
                expected = {"path": row["path"], "export": row, "target_mode": "100644",
                            "target_sha256": digest(data), "target_blob": git_blob}
                if (parity["frontier_cache"]["export_adaptation"] != expected
                        or digest(data) != FRONTIER_EXPORT_SHA256):
                    errors.append("frontier exact approved export adaptation changed")
                continue
            if row["path"] in WORKFLOW_EXPORT_DIGESTS:
                adaptation = next(item for item in adaptations if item["path"] == row["path"])
                expected = {"path": row["path"], "export": row, "target_mode": "100644",
                            "target_sha256": digest(data), "target_blob": git_blob}
                if adaptation != expected or digest(data) != WORKFLOW_EXPORT_DIGESTS[row["path"]]:
                    errors.append("workflow exact approved export adaptation changed: " + row["path"])
                continue
            if digest(data) != row["sha256"] or git_blob != row["source_blob"] or row["mode"] != "100644":
                errors.append("approved export file changed: " + row["path"])
        actual = {str(p.relative_to(Path(root) / PAYLOAD)) for p in (Path(root) / PAYLOAD).rglob("*") if not p.is_dir() or p.is_symlink()}
        expected = {row["path"][len(PAYLOAD) + 1:] for row in record["frozen_files"] if row["path"].startswith(PAYLOAD + "/")}
        inventory = read_bytes(root, ".github/distribution/payload.v1.tsv")
        rows = [line.split(b"\t") for line in inventory.splitlines() if line and not line.startswith(b"#")]
        if actual != {row[0].decode("utf-8") for row in rows}:
            errors.append("payload entries differ from the manifest path set")
        layout = b"\n".join(sorted(b"\t".join(row[:2]) for row in rows)) + b"\n"
        layout_sha256 = parity.get("payload_layout_sha256")
        if not isinstance(layout_sha256, str) or re.fullmatch(r"[0-9a-fA-F]{64}", layout_sha256) is None:
            errors.append("source parity payload_layout_sha256 must be a 64-hex string")
        elif layout_sha256 != digest(layout):
            errors.append("source parity payload_layout_sha256 differs from the canonical payload inventory layout")
        payload_changes = {}
        for key in ("added_payload_files", "removed_payload_files"):
            paths = parity.get(key)
            if (not isinstance(paths, list)
                    or any(not isinstance(path, str) or path in ("", ".")
                           or PurePosixPath(path).is_absolute() or str(PurePosixPath(path)) != path
                           or ".." in PurePosixPath(path).parts
                           or any(character in path for character in "\x00\t\r\n\\")
                           for path in paths)):
                errors.append("source parity " + key + " must be a list of destination-path strings")
            else:
                payload_changes[key] = set(paths)
        if len(payload_changes) == 2:
            added = payload_changes["added_payload_files"]
            removed = payload_changes["removed_payload_files"]
            inventory_paths = {row[0].decode("utf-8") for row in rows}
            if added & removed:
                errors.append("source parity added_payload_files and removed_payload_files must be disjoint")
            if added & expected:
                errors.append("source parity added_payload_files must not contain initial payload paths")
            if not removed <= expected:
                errors.append("source parity removed_payload_files must be a subset of initial payload paths")
            if inventory_paths != (expected | added) - removed:
                errors.append("source parity payload paths must equal (initial paths union added_payload_files) minus removed_payload_files")
        manifest = bound_json(root, HISTORY, HISTORY_SHA256)
        if record["fixture_manifest_sha256"] != HISTORY_SHA256 or len(manifest["entries"]) != 20:
            raise ValueError("fixture inventory")
        expected_blobs = {row["sha256"] for row in manifest["entries"]}
        actual_blobs = {p.name for p in (Path(root) / "tests/fixtures/history/blobs").iterdir()}
        if actual_blobs != expected_blobs:
            errors.append("historical fixture inventory changed")
        for row in manifest["entries"]:
            history_bytes(root, commit=row["source_commit"], path=row["source_path"])
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError, StopIteration):
        errors.append("product export or historical fixture is missing, unsafe or unbound")
    return errors


def validate_navigation(root):
    errors = []
    root = Path(root)
    try:
        docs = list(PUBLIC_DOCS) + [str(p.relative_to(root)) for p in (root / PAYLOAD).rglob("*.md")]
        for name in docs:
            text = read_bytes(root, name).decode()
            references = re.findall(r'\[[^\]]+\]\(([^)]+)\)|(?:href|src)="([^"]+)"', text)
            for markdown, html in references:
                target = (markdown or html).split("#", 1)[0]
                if not target or re.match(r"https?://|mailto:", target):
                    continue
                if target.startswith("/") or ":" in target:
                    errors.append("unsafe document link: " + name)
                    continue
                destination = (root / name).parent / target
                destination.resolve().relative_to(root.resolve())
                if not destination.exists() or destination.is_symlink():
                    errors.append("missing document link: " + name + " -> " + target)
        agents = read_bytes(root, "AGENTS.md").decode()
        if len(agents.splitlines()) > 60 or not all(t in agents for t in ("one active writer", "merge authority", "private paths")):
            errors.append("contributor authority/privacy boundary missing")
        readme = read_bytes(root, "README.md").decode()
        if not all(t in readme for t in ("native Windows", "docs/known-limitations.md", "docs/product-scope.md")):
            errors.append("README product limits missing")
        for name in PUBLIC_DOCS:
            text = read_bytes(root, name).decode()
            if name == "docs/parity-status.md":
                # Only complete links inside this dated current-state section
                # may cite these two exact public receipts. Historical links
                # elsewhere, neighboring Issues and altered fragments refuse.
                prefix, heading, current = text.partition("## Current acceptance as of 2026-09-23\n")
                section, following, rest = current.partition("\n## ")
                section = re.sub(r'\[[^\]]+\]\(([^)]+)\)',
                    lambda match: "[accepted public receipt]" if match.group(1) in CURRENT_RECEIPTS else match.group(0), section)
                text = prefix + heading + section + following + rest
            if name in (PILOT_REPORT, EC02_REPORT, EC04_REPORT):
                # Fixed-format dated report only: plain bullet links, no raw
                # HTML, fences or Setext structures. Other ATX headings end it.
                # Each report has its own exact date and receipts; the
                # sets are not interchangeable or a general Issue exception.
                heading, receipts = {
                    PILOT_REPORT: ("## Source receipts (2026-10-07)\n", PILOT_RECEIPTS),
                    EC02_REPORT: ("## Source receipts (2026-10-08)\n", EC02_RECEIPTS),
                    EC04_REPORT: ("## Source receipts (2026-10-09)\n", EC04_RECEIPTS),
                }[name]
                lines = text.splitlines(keepends=True)
                if (lines.count(heading) == 1
                        and not re.search(r"[<>]|^ {0,3}(?:`{3,}|~{3,}|(?:=+|-+)[ \t]*$)", text, re.M)):
                    index = lines.index(heading)
                    prefix = "".join(lines[:index])
                    following = "".join(lines[index + 1:])
                    # Match LF, CRLF and CR boundaries without changing source offsets.
                    end = re.search(r"(?m)(?:^|(?<=\r)) {0,3}#{1,6}(?=[ \t\r\n]|$)", following)
                    section = following[:end.start()] if end else following
                    rest = following[end.start():] if end else ""
                    section = re.sub(r'(?m)^- \[([^\[\]`\\\n<>]+)\]\(([^)\n]+)\)$',
                        lambda match: "- " + match.group(1) + " (permitted pilot receipt)"
                        if match.group(2) in receipts else match.group(0), section)
                    text = prefix + heading + section + rest
            if re.search(r"agentic-dev-kit-for-codex/(?:issues|pull)/[0-9]+", text):
                errors.append("historical Issue/PR points to new repository: " + name)
        for name in (".github/ISSUE_TEMPLATE/ai-task.yml", ".github/ISSUE_TEMPLATE/epic.yml"):
            text = read_bytes(root, name).decode()
            if not all(token in text for token in ("name:", "description:", "body:", "required: true", "Acceptance")):
                errors.append("contributor Issue template incomplete")
        read_bytes(root, ".github/ISSUE_TEMPLATE/config.yml")
    except (OSError, ValueError, UnicodeError, KeyError, TypeError):
        errors.append("public documentation or navigation is uncheckable")
    return errors


def validate_policy(root):
    errors = []
    root = Path(root)
    try:
        workflow = read_bytes(root, ".github/workflows/ci.yml").decode()
        required = ("permissions: {}", "  quality:", "  conformance:", "contents: read",
                    "persist-credentials: false", "fetch-depth: 1")
        commands = ("python3 -I .github/scripts/check-product.py",
                    "python3 -I .github/scripts/check-installer.py",
                    "bash .github/scripts/tests/test-scaffold-init.sh",
                    'python3 -I .github/scripts/install-ci-tools.py --lock .github/governance/ci-tools.lock.v1.json --destination "$RUNNER_TEMP/agentic-ci-tools" --check-repository',
                    "bash .github/scripts/check-action-pins.sh",
                    "bash .github/scripts/tests/test-action-pins.sh",
                    "bash .github/scripts/check-workflow-permissions.sh",
                    "bash .github/scripts/tests/test-workflow-permissions.sh",
                    "python3 -I -m compileall -q .github/scripts tests/conformance",
                    "$PSVersionTable.PSVersion.ToString()",
                    "python3 -I -m unittest discover -s tests/conformance -p 'test_*.py'")
        runs = re.findall(r"^        run: ([^\n]+)$", workflow, re.M)
        if (any(token not in workflow for token in required)
                or runs != list(commands)):
            errors.append("mandatory product CI edge missing")
        # Bind the native shell to the complete required step, not a token elsewhere.
        pwsh_step = ("      - name: Require real PowerShell test host\n"
                     "        shell: pwsh\n"
                     "        run: $PSVersionTable.PSVersion.ToString()\n")
        if pwsh_step not in re.split(r"(?=^      - )", workflow, flags=re.M):
            errors.append("mandatory native PowerShell CI step missing or changed")
        if re.search(r"check-phase|check-runtime|check-repository-policy|conformance-catalog|check-skills|check-ledger|check-portable|continue-on-error|if:", workflow):
            errors.append("unsupported or bypassed product CI edge")
        actual = {p.name for p in (root / "tests/conformance").glob("test_*.py")}
        if actual != set(TEST_MODULES):
            errors.append("mandatory product conformance modules changed")
        for name in TEST_MODULES:
            read_bytes(root, "tests/conformance/" + name)
        for forbidden in (".agents", ".codex", "docs/context", "docs/planning", "docs/agreements",
                          "tests/runtime", "tests/ledger", "tests/conformance/results.json",
                          ".github/scripts/codex-exec-adapter.py", ".github/governance/source-first-completion.v1.json"):
            if (root / forbidden).exists():
                errors.append("predecessor development surface present: " + forbidden)
        for name in PUBLIC_DOCS:
            data = read_bytes(root, name).decode()
            if re.search(r"/Users/|/home/[A-Za-z]|(?:gh[pousr]_|github_pat_)[A-Za-z0-9]{16,}", data):
                errors.append("public documentation contains private-path or credential pattern")
    except (OSError, ValueError, UnicodeError, TypeError):
        errors.append("product CI/policy is uncheckable")
    return errors


def validate_companion_access(root):
    """Bind published commands to separately reviewed immutable revisions."""
    errors = []
    try:
        guide = read_bytes(root, COMPANION_GUIDE).decode()
        matches = re.findall(r"<!-- BEGIN (companion-[a-z]+) -->\n```bash\n(.*?)\n```\n<!-- END \1 -->", guide, re.S)
        if (len(matches) != 3 or {name for name, _ in matches} != set(COMPANION_BLOCKS)
                or guide.count("<!-- BEGIN companion-") != 3
                or guide.count("<!-- END companion-") != 3):
            raise ValueError("missing or duplicated command")
        export = bound_json(root, EXPORT, EXPORT_SHA256)
        for name, block in matches:
            helper, command_digest = COMPANION_BLOCKS[name]
            path = ".github/scripts/" + helper
            rows = [row for row in export["frozen_files"] if row["path"] == path]
            if len(rows) != 1 or rows[0]["mode"] != "100644":
                raise ValueError("unbound helper")
            data = read_bytes(root, path)
            expected = WORKFLOW_EXPORT_DIGESTS[path] if name == "companion-governance" else rows[0]["sha256"]
            # Verify the published governance pin independently of the checkout helper.
            published = digest(read_bytes(root, PUBLISHED_GOVERNANCE)) if name == "companion-governance" else expected
            revision = GOVERNANCE_COMPANION_REVISION if name == "companion-governance" else COMPANION_REVISION
            if (digest(data) != expected
                    or digest(block.encode()) != command_digest
                    or not re.fullmatch(r"[0-9a-f]{40}", revision)
                    or "  revision=" + revision + "\n" not in block
                    or "  expected=" + published + "\n" not in block
                    or 'https://raw.githubusercontent.com/mochan-tk/agentic-dev-kit-for-codex/$revision/' + path + '"' not in block):
                errors.append("fixed companion command or helper binding changed: " + name)
        if "docs/distribution/companion-checks.md" not in read_bytes(root, "README.md").decode():
            errors.append("README companion command navigation missing")
        read_bytes(root, "tests/conformance/test_companion_access.py")
    except (OSError, ValueError, UnicodeError, KeyError, TypeError):
        errors.append("mandatory companion commands are missing, unsafe or unbound")
    return errors


def validate_adopter_ci(root):
    """Mandatory product-only addon gate; legacy installer fixtures stay closed."""
    errors = []
    try:
        record = bound_json(root, ADOPTER_RECORD, ADOPTER_RECORD_SHA256)
        if (set(record) != {"schema", "source_repository", "source_commit", "source_files",
                            "scope", "evidence", "target_files"}
                or record["schema"] != "adopter-ci-provenance/v1"
                or record["source_repository"] != "mochan-tk/agentic-dev-kit-for-copilot"
                or record["source_commit"] != "446071c76f14f5fbda37a0eef1b6eafa0a3ab897"
                or record["source_files"] != ADOPTER_SOURCE_FILES
                or record["scope"] != "optional-task-metadata-and-retarget-checks-with-default-kit-gate"
                or record["evidence"] != "actual-local-tools-synthetic-GitHub-not-live-adopter-rollout"
                or [row["path"] for row in record["target_files"]] != list(ADOPTER_TARGETS)):
            raise ValueError("addon source/scope binding")
        for row in record["target_files"]:
            data = read_bytes(root, row["path"])
            if row != {"path": row["path"], "mode": "100644", "sha256": digest(data)}:
                raise ValueError("addon current digest")
        sensor_path = ".github/distribution/adopter-ci/check-adopter-ci.py"
        spec = importlib.util.spec_from_file_location("adopter_product_check", Path(root) / sensor_path)
        sensor = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sensor)
        if sensor.METADATA_SHA256 != digest(read_bytes(root, ".github/distribution/adopter-ci/task-ritual.yml")):
            raise ValueError("addon template binding")
        if sensor.RITUAL_SHA256 != WORKFLOW_EXPORT_DIGESTS[PAYLOAD + "/.github/scripts/check-task-ritual.sh"]:
            raise ValueError("addon installed ritual binding")
        supported = ("name: Application\non:\n  pull_request:\n"
                     "    types: [opened, synchronize, reopened]\npermissions:\n  contents: read\n"
                     "concurrency:\n  group: application-${{ github.event.pull_request.number }}\n"
                     "  cancel-in-progress: true\njobs:\n  quality:\n    runs-on: ubuntu-latest\n"
                     "    steps:\n      - run: python3 -m unittest discover\n")
        sensor.code_contract(supported.encode(), ["quality"])
        for before, after in (("  quality:\n", "  quality:\n    if: false\n"),
                              ("      - run:", "      - continue-on-error: true\n        run:"),
                              ("python3 -m unittest discover", "true"),
                              ("python3 -m unittest discover", "echo check"),
                              ("python3 -m unittest discover", '" true "'),
                              ("python3 -m unittest discover", "|\n          # disabled verification"),
                              ("python3 -m unittest discover", "|\n          true\n"),
                              ("python3 -m unittest discover", "|\n          echo first\n          echo second"),
                              ("python3 -m unittest discover", "# disabled verification"),
                              ("      - run:", "      - name: {}\n        run:"),
                              ("      - run:", "      - working-directory: {}\n        run:"),
                              ("      - run:", "      - with: {}\n        run:"),
                              ("    steps:\n", "    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n        shell: bash\n"),
                              ("reopened]", "reopened, edited]"),
                              ("application-${{", "adopter-metadata-${{")):
            try:
                sensor.code_contract(supported.replace(before, after).encode(), ["quality"])
            except sensor.Fault:
                continue
            raise ValueError("addon mandatory negative guard missing")
        if "docs/distribution/adopter-ci.md" not in read_bytes(root, "README.md").decode():
            raise ValueError("addon navigation")
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError, ImportError):
        errors.append("mandatory adopter CI addon is missing, unsafe or unbound")
    return errors


def validate_feedback_delivery(root):
    """Product-only delivery contract; installer partial fixtures stay closed."""
    try:
        record = bound_json(root, FEEDBACK_RECORD, FEEDBACK_RECORD_SHA256)
        if (set(record) != set(FEEDBACK_CONTRACT) | {"target_files", "export_adaptations", "block_sha256"}
                or any(record.get(key) != value for key, value in FEEDBACK_CONTRACT.items())):
            raise ValueError("feedback source/scope contract")
        expected = [{"path": path, "mode": "100644", "sha256": digest(read_bytes(root, path))}
                    for path in sorted(FEEDBACK_TARGET_DIGESTS)]
        if record["target_files"] != expected or any(row["sha256"] != FEEDBACK_TARGET_DIGESTS[row["path"]] for row in expected):
            raise ValueError("feedback exact reviewed bytes")
        export = bound_json(root, EXPORT, EXPORT_SHA256)
        originals = {row["path"]: row for row in export["frozen_files"]}
        adaptations = []
        for path in sorted(FEEDBACK_EXPORT_DIGESTS):
            data = read_bytes(root, path)
            adaptations.append({"path": path, "export": originals[path], "target_mode": "100644",
                "target_sha256": digest(data), "target_blob": hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()})
        if record["export_adaptations"] != adaptations:
            raise ValueError("feedback original export boundary")
        guide = read_bytes(root, FEEDBACK_GUIDE).decode()
        matches = re.findall(r"<!-- BEGIN feedback-delivery -->\n```bash\n(.*?)\n```\n<!-- END feedback-delivery -->", guide, re.S)
        if (len(matches) != 1 or guide.count("<!-- BEGIN feedback-delivery -->") != 1
                or guide.count("<!-- END feedback-delivery -->") != 1
                or digest(matches[0].encode()) != FEEDBACK_BLOCK_SHA256
                or record["block_sha256"] != FEEDBACK_BLOCK_SHA256):
            raise ValueError("feedback actual command")
        readme = read_bytes(root, "README.md").decode()
        if FEEDBACK_GUIDE not in readme or "https://github.com/mochan-tk/agentic-dev-kit-for-codex/issues/new?template=feedback.yml" not in readme:
            raise ValueError("feedback navigation")
        return []
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError):
        return ["mandatory feedback delivery is missing, unsafe or unbound"]


def validate_ongoing_improvement(root):
    """Product-only integrity plus mandatory behavior; no installer expansion."""
    try:
        record = bound_json(root, IMPROVEMENT_RECORD, IMPROVEMENT_RECORD_SHA256)
        if (set(record) != {"schema", "source_repository", "source_commit", "source_files", "scope", "evidence", "target_files"}
                or record["schema"] != "ongoing-improvement-provenance/v1"
                or record["source_repository"] != "mochan-tk/agentic-dev-kit-for-copilot"
                or record["source_commit"] != "446071c76f14f5fbda37a0eef1b6eafa0a3ab897"
                or record["source_files"] != IMPROVEMENT_SOURCE_FILES
                or record["scope"] != "explicit-source-checkout-companions-and-inert-templates-preserving-all-47-payload-files"
                or record["evidence"] != "actual-local-tools-synthetic-GitHub-HTTP-not-live-activation"
                or [row["path"] for row in record["target_files"]] != list(IMPROVEMENT_TARGETS)):
            raise ValueError("improvement source/scope/inventory")
        for row in record["target_files"]:
            if row != {"path": row["path"], "mode": "100644", "sha256": digest(read_bytes(root, row["path"]))}:
                raise ValueError("improvement file binding")
        for name, expected in IMPROVEMENT_TEMPLATE_DIGESTS.items():
            if digest(read_bytes(root, ".github/distribution/ongoing-improvement/" + name)) != expected:
                raise ValueError("improvement workflow authority")
            if (Path(root) / ".github/workflows" / name).exists():
                raise ValueError("improvement template unexpectedly active")
        for name, mode in (("retro-hygiene.sh", "retro"), ("feedback-triage.sh", "feedback")):
            data = read_bytes(root, ".github/scripts/" + name).decode()
            expected_lines = ["set -euo pipefail", "export LC_ALL=C",
                              'script_dir="$(CDPATH=\'\' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"',
                              'exec python3 -I "$script_dir/ongoing-improvement.py" ' + mode + ' "$@"']
            if [line for line in data.splitlines() if line and not line.startswith("#")] != expected_lines:
                raise ValueError("improvement wrapper authority")
        spec = importlib.util.spec_from_file_location("improvement_product_check", Path(root) / ".github/scripts/ongoing-improvement.py")
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        if (helper.OFFICIAL_URL != "https://learn.chatgpt.com/docs/changelog"
                or (helper.PAGE_SIZE, helper.MAX_PAGES, helper.MAX_ISSUES, helper.MAX_COMMENTS,
                    helper.MAX_BYTES, helper.MAX_TOTAL_BYTES, helper.MAX_CALLS, helper.FILE_LIMIT)
                != (50, 11, 500, 200, 2097152, 16777216, 512, 262144)):
            raise ValueError("improvement resource or network boundary")

        def refuses(function, *args):
            try:
                function(*args)
            except helper.Fault:
                return
            raise ValueError("improvement mandatory negative guard")

        baseline = read_bytes(root, helper.BASELINE)
        baseline_value = helper.baseline_record(baseline)
        for mutation in ({"url": "https://evil.invalid/"}, {"url": "https://user:secret@learn.chatgpt.com/docs/changelog"},
                         {"kind": "version"}, {"sha256": "unknown"}, {"extra": True}):
            refuses(helper.baseline_record, json.dumps(dict(baseline_value, **mutation)).encode())
        for invalid in (b'{"x":1,"x":2}', b"NaN", b"Infinity", b"-Infinity"):
            refuses(helper.parse_json, invalid)
        html = b"<html>synthetic checkpoint</html>"
        response = b"HTTP/2 200\r\ncontent-type: text/html\r\n\r\n" + html
        if helper.checkpoint_response(response, digest(html))["status"] != "unchanged":
            raise ValueError("improvement checkpoint positive guard")
        if helper.checkpoint_response(response, "0" * 64)["status"] != "changed":
            raise ValueError("improvement changed checkpoint guard")
        for bad in (response.replace(b"200", b"302"), response.replace(b"text/html", b"text/plain"),
                    response.replace(b"<html>", b"PRIVATE"), response.replace(b"\r\n\r\n", b"\r\nlocation: https://evil.invalid/\r\n\r\n")):
            refuses(helper.checkpoint_response, bad, digest(html))
        if helper.classification("ordinary", helper.MARKER + "\nreport") != "matched" or helper.classification("[adopter-feedback] form", "ordinary") != "matched":
            raise ValueError("improvement routing positive guard")
        for title, body in (("ordinary", "> " + helper.MARKER), ("ordinary", "context\n" + helper.MARKER),
                            ("[adopter-feedback] form", "<!-- adopter-feedback:v2 -->"),
                            ("[adopter-feedback] form", "> " + helper.MARKER), ("[adopter-feedback]suffix", "ordinary")):
            if helper.classification(title, body) != "not-matched":
                raise ValueError("improvement routing negative guard")
        reference = "https://github.com/fixture/example/pull/22#discussion_r123"
        if helper.evidence("[review](" + reference + ")\ncontext") != {reference}:
            raise ValueError("improvement existing filing format")
        if helper.evidence("Occurrence:\n" + reference, occurrence=True) != {reference}:
            raise ValueError("improvement existing occurrence format")
        for body in ("no evidence", "> " + reference, "```text\n~~~\n" + reference + "\n~~~\n```",
                     "````text\n```\n" + reference + "\n```\n````"):
            refuses(helper.evidence, body)
        if helper.evidence("discussion\nOccurrence: " + reference, occurrence=True):
            raise ValueError("improvement discussion evidence guard")
        report = {"schema": "ongoing-improvement/v1", "repository": "https://github.com/fixture/example", "period": "2026-09",
                  "ledger": "observed-empty", "candidates": [], "budget": [], "platform": {}, "publication": "read-only"}
        if helper.report_period(helper.REPORT_MARKER + "\n" + json.dumps(report, separators=(",", ":"))) != "2026-09":
            raise ValueError("improvement same-period identity guard")
        refuses(helper.report_period, "<!-- ongoing-improvement:v2 -->\n{}")
        refuses(helper.report_period, helper.REPORT_MARKER + "\n{bad}")
        class PageFixture:
            def __init__(self, pages):
                self.pages = iter(pages)

            def api(self, endpoint):
                return next(self.pages)

        ledger = helper.Ledger(PageFixture([[{"id": 1}]]), "fixture/example", None)
        if ledger.pages("repos/fixture/example/issues", lambda row: row, 500) != [{"id": 1}]:
            raise ValueError("improvement pagination positive guard")
        for pages in ([[{"id": 1}, {"id": 1}]], [None], [[{"id": n} for n in range(51)]]):
            ledger.transport = PageFixture(pages)
            refuses(ledger.pages, "repos/fixture/example/issues", lambda row: row, 500)
        class FeedbackFixture:
            def __init__(self, changed=False):
                self.reads = 0
                self.changed = changed

            def one(self, number):
                self.reads += 1
                return {"pull_request": False, "title": "ordinary", "body": helper.MARKER,
                        "url": "https://github.com/fixture/example/issues/1", "labels": ["from:adopter"],
                        "snapshot": self.reads if self.changed else 1}

            def label(self, name):
                if name != "from:adopter":
                    raise ValueError("unexpected label")

        if helper.feedback(FeedbackFixture(), 1, False)["publication"] != "read-only":
            raise ValueError("improvement default observation guard")
        if helper.feedback(FeedbackFixture(), 1, True)["publication"] != "verified-noop":
            raise ValueError("improvement label no-op guard")
        refuses(helper.feedback, FeedbackFixture(changed=True), 1, True)
        if "docs/distribution/ongoing-improvement.md" not in read_bytes(root, "README.md").decode():
            raise ValueError("improvement navigation")
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError, ImportError):
        return ["mandatory ongoing improvement companion is missing, unsafe or unbound"]
    return []


def validate_pr_monitor(root):
    """Mandatory closed provenance, independent code binding and executable guards."""
    try:
        record = bound_json(root, MONITOR_RECORD, MONITOR_RECORD_SHA256)
        if (set(record) != set(MONITOR_CONTRACT) | {"target_files"}
                or any(record[key] != value for key, value in MONITOR_CONTRACT.items())
                or [row["path"] for row in record["target_files"]] != list(MONITOR_TARGETS)):
            raise ValueError("monitor contract")
        for row in record["target_files"]:
            if row != {"path": row["path"], "mode": "100644", "sha256": digest(read_bytes(root, row["path"]))}:
                raise ValueError("monitor target binding")
        if digest(read_bytes(root, ".github/scripts/pr-monitor.py")) != MONITOR_SCRIPT_SHA256:
            raise ValueError("monitor independent implementation binding")
        if "docs/distribution/pr-monitor.md" not in read_bytes(root, "README.md").decode():
            raise ValueError("monitor navigation")
        spec = importlib.util.spec_from_file_location("monitor_product_check", Path(root) / ".github/scripts/pr-monitor.py")
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        if (helper.PAGE_SIZE, helper.MAX_PAGES, helper.MAX_PRS, helper.MAX_CHECKS, helper.MAX_REVIEWS,
                helper.MAX_EXPECTED, helper.MAX_BYTES, helper.MAX_TOTAL_BYTES, helper.MAX_CALLS,
                helper.FILE_LIMIT, helper.INVOCATION_SECONDS, helper.COMMAND_SECONDS) != (
                50, 11, 25, 500, 500, 20, 2097152, 16777216, 512, 2097152, 120, 20):
            raise ValueError("monitor bounds")

        def refuses(function, *args):
            try:
                function(*args)
            except helper.Fault:
                return
            raise ValueError("monitor mandatory negative guard")

        sink = io.StringIO()
        helper.publish("bounded\n", sink, time.monotonic() + 1)
        if sink.getvalue() != "bounded\n":
            raise ValueError("monitor publication positive guard")
        sink = io.StringIO()
        refuses(helper.publish, "bounded\n", sink, time.monotonic() - 1)
        if sink.getvalue():
            raise ValueError("monitor expired publication guard")
        helper.cancel(None, None)
        try:
            refuses(helper.publish, "bounded\n", sink, time.monotonic() + 1)
            if sink.getvalue():
                raise ValueError("monitor cancelled publication guard")
        finally:
            helper._cancelled = False
        with tempfile.TemporaryDirectory(prefix="monitor-product-") as temporary:
            directory = Path(temporary).resolve()
            target = directory / "previous.json"
            target.write_bytes(b"physical-report")
            child = directory / "real" / "child"
            child.mkdir(parents=True)
            (child.parent / target.name).write_bytes(b"different-report")
            link = directory / "linked"
            link.symlink_to(child, target_is_directory=True)
            if helper.safe_read(str(child) + "/../../" + target.name)[0] != b"physical-report":
                raise ValueError("monitor physical parent-path guard")
            for suffix in ("/", "//", "/.", "/./", "/..", "/../", "/../.", "/.//"):
                refuses(helper.safe_read, str(target) + suffix)
            dotted = directory / "previous.json."
            dotted.write_bytes(b"dotted-report")
            if helper.safe_read(str(directory) + "/./" + dotted.name)[0] != b"dotted-report":
                raise ValueError("monitor literal filename positive guard")
            try:
                helper.safe_read(str(link) + "/../" + target.name)
            except (helper.Fault, OSError):
                pass
            else:
                raise ValueError("monitor symlink parent-path guard")

        expected = [{"name": "quality", "app_id": 1}]
        head = "a" * 40
        base = "b" * 40
        repo = "fixture/example"
        run = {"id": 20, "name": "quality", "app_id": 1, "head_sha": head,
               "status": "completed", "conclusion": "success"}
        row = {"id": 1001, "number": 1, "draft": False, "updated_at": "2026-01-01T00:00:00Z",
               "head": {"sha": head, "repository_id": 91, "ref": "topic"},
               "base": {"sha": base, "repository_id": 90, "ref": "main"}}
        good = helper.pr_observation(row, [run], [], expected, repo)
        if good["state"] != "NO_ACTION" or good["head"] != row["head"] or good["base"] != row["base"]:
            raise ValueError("monitor identity positive guard")
        for conclusion in ("failure", "timed_out", "cancelled", "action_required", "startup_failure"):
            if helper.pr_observation(row, [dict(run, conclusion=conclusion)], [], expected, repo)["state"] != "ACTION_REQUIRED":
                raise ValueError("monitor failure guard")
        if helper.pr_observation(row, [dict(run, status="queued", conclusion=None)], [], expected, repo)["state"] != "WAITING":
            raise ValueError("monitor waiting guard")
        for rows in ([], [dict(run, app_id=2)], [run, dict(run, id=21)],
                     [run, dict(run, id=21, app_id=2)], [dict(run, conclusion="skipped")]):
            refuses(helper.selected_checks, rows, expected, repo)
        old = {"id": 30, "user_id": 50, "state": "CHANGES_REQUESTED", "commit_sha": "c" * 40,
               "submitted_at": "2026-01-02T00:00:00Z"}
        comment = dict(old, id=1, state="COMMENTED", submitted_at="2026-01-03T00:00:00Z")
        if helper.pr_observation(row, [run], [old, comment], expected, repo)["state"] != "ACTION_REQUIRED":
            raise ValueError("monitor old decisive review guard")
        if helper.pr_observation(row, [run], [old, dict(comment, state="DISMISSED")], expected, repo)["state"] != "NO_ACTION":
            raise ValueError("monitor dismissal guard")
        refuses(helper.selected_reviews, [old, dict(old, id=31, state="APPROVED")], repo, 1)
        for bad in (b'{"x":1,"x":2}', b"NaN", b"Infinity", b"-Infinity", b"\xff"):
            refuses(helper.parse_json, bad)
        if helper.response("HTTP/2 200\r\nContent-Type: application/json\r\n\r\n[]")[0] != []:
            raise ValueError("monitor HTTP positive guard")
        for bad in ("HTTP/2 403\r\nContent-Type: application/json\r\n\r\n[]",
                    "HTTP/2 200\r\nContent-Type: application/json\r\nContent-Encoding: gzip\r\n\r\n[]",
                    "HTTP/2 200\r\nContent-Type: application/json\r\ncontent-type: application/json\r\n\r\n[]"):
            refuses(helper.response, bad)
        previous = helper.blank_report(repo, expected)
        previous["pull_requests"] = [good]
        helper.previous_report(helper.canonical(previous), repo, expected)
        refuses(helper.previous_report, helper.canonical(dict(previous, delivery=True)), repo, expected)
        refuses(helper.previous_report, helper.canonical(previous), "foreign/repo", expected)
        bad = dict(previous, pull_requests=[dict(good, state="ACTION_REQUIRED")])
        refuses(helper.previous_report, helper.canonical(bad), repo, expected)
        failed = helper.blank_report(repo, expected)
        failed["pull_requests"] = [helper.pr_observation(row, [dict(run, conclusion="failure")], [], expected, repo)]
        failed["state"] = "ACTION_REQUIRED"
        current = helper.blank_report(repo, expected)
        current["pull_requests"] = [good]
        helper.compare(current, failed)
        if current["comparison"]["pull_requests"][0]["indicator"] != "observed-recovery":
            raise ValueError("monitor same identity recovery guard")
        retarget = dict(row, base=dict(row["base"], ref="other"))
        current["pull_requests"] = [helper.pr_observation(retarget, [run], [], expected, repo)]
        helper.compare(current, failed)
        if current["comparison"]["pull_requests"][0]["indicator"] != "changed":
            raise ValueError("monitor retarget comparison guard")

        class Capture:
            def command(self, args):
                if args != ["gh", "api", "--hostname", "github.com", "--method", "GET", "--include",
                            "-H", "Accept: application/vnd.github+json", "-H",
                            "X-GitHub-Api-Version: 2022-11-28", "repos/fixture/example/pulls"]:
                    raise ValueError("monitor GET-only transport")
                return "HTTP/2 200\r\nContent-Type: application/json\r\n\r\n[]"
        helper.Transport.api(Capture(), "repos/fixture/example/pulls")
        helper.cancel(None, None)
        try:
            refuses(helper.require, True)
        finally:
            helper._cancelled = False

        class Snapshot:
            def __init__(self, drift=False):
                self.repo, self.drift, self.reads = repo, drift, 0
            def inventory(self):
                self.reads += 1
                return [] if self.drift and self.reads > 1 else [row]
            def detail(self, number):
                return row
            def checks(self, value):
                return [run]
            def reviews(self, value):
                return []
        if helper.observe(Snapshot(), expected)["pull_requests"] != [good]:
            raise ValueError("monitor observation positive guard")
        refuses(helper.observe, Snapshot(True), expected)
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError, ImportError):
        return ["mandatory manual PR monitor is missing, unsafe or unbound"]
    return []


def validate(root):
    root = Path(root)
    errors = (release_lock.validate(root) + validate_export(root) + validate_navigation(root) + validate_policy(root)
              + validate_companion_access(root) + validate_adopter_ci(root) + validate_ongoing_improvement(root)
              + validate_feedback_delivery(root) + validate_pr_monitor(root))
    try:
        spec = importlib.util.spec_from_file_location("installer_product_check", root / ".github/scripts/check-installer.py")
        checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)
        errors += (checker.validate(root) + checker.validate_connector_companion(root)
                   + checker.validate_governance_procedures(root) + checker.validate_bootstrap(root)
                   + checker.validate_explicit_update(root) + checker.validate_workflow_parity(root)
                   + checker.validate_frontier_cache(root) + checker.validate_boundary_repair(root)
                   + checker.validate_final_boundary(root))
    except (OSError, ValueError, ImportError, AttributeError, TypeError):
        errors.append("mandatory installer validation unavailable")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    errors = validate(args.root)
    for error in errors:
        print("ERROR: " + error)
    if errors:
        return 1
    print("Product integrity: manifest-driven payload paths with bounded current adaptations; 20 immutable historical entries plus accepted workflow baseline; complete product checks and navigation. Offline evidence only.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
