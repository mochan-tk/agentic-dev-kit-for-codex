#!/usr/bin/env python3
"""Generate/check the source-only current-release digest lock (no network/Git)."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat

LOCK = ".github/distribution/release-lock.v1.json"
PARITY = ".github/distribution/source-parity.v1.json"
INVENTORY = ".github/distribution/payload.v1.tsv"
PAYLOAD = ".github/distribution/payload/"
ENGINE = ".github/scripts/scaffold-install.sh"
FIXTURE = "tests/conformance/test_connector_validation.py"
GUIDE = "docs/distribution/companion-checks.md"
RECORDS = tuple(".github/distribution/" + name + ".v1.json" for name in (
    "adopter-ci", "feedback-delivery", "ongoing-improvement", "pr-monitor"))
BLOCKS = ("companion-governance", "companion-worktree", "companion-connectors")
# Closed set of current file digests formerly duplicated in source checkers,
# plus the metadata dependency of the standalone adopter checker.
FILE_DIGESTS = (
    '.github/ISSUE_TEMPLATE/feedback.yml',
    '.github/distribution/adopter-ci/check-adopter-ci.py',
    '.github/distribution/adopter-ci/task-ritual.yml',
    '.github/distribution/ongoing-improvement/adopter-feedback.yml',
    '.github/distribution/ongoing-improvement/retro-hygiene.yml',
    '.github/distribution/payload.v1.tsv',
    '.github/distribution/payload/.agents/skills/plan-management/SKILL.md',
    '.github/distribution/payload/.agents/skills/plan-management/scripts/frontier.sh',
    '.github/distribution/payload/.agents/skills/plan-management/templates/task-body.md',
    '.github/distribution/payload/.agents/skills/project-onboarding/SKILL.md',
    '.github/distribution/payload/.agents/skills/retro/SKILL.md',
    '.github/distribution/payload/.agents/skills/session-orchestration/SKILL.md',
    '.github/distribution/payload/.agents/skills/verification/SKILL.md',
    '.github/distribution/payload/.github/ISSUE_TEMPLATE/ai-task.yml',
    '.github/distribution/payload/.github/PULL_REQUEST_TEMPLATE.md',
    '.github/distribution/payload/.github/codex-instructions.md',
    '.github/distribution/payload/.github/docs/agreements/retro-log.md',
    '.github/distribution/payload/.github/scripts/check-kit-gate.py',
    '.github/distribution/payload/.github/scripts/check-task-ritual.sh',
    '.github/distribution/payload/.github/scripts/setup-project.sh',
    '.github/distribution/payload/.github/scripts/setup-ruleset.sh',
    '.github/distribution/payload/.github/scripts/tuning-status.sh',
    '.github/distribution/payload/.github/workflows/kit-gate.yml',
    '.github/distribution/payload/README.md',
    '.github/scripts/feedback-lib.sh',
    '.github/scripts/governance-status.sh',
    '.github/scripts/pr-monitor.py',
    '.github/scripts/report-installer-failure.sh',
    '.github/scripts/scaffold-init.ps1',
    '.github/scripts/scaffold-init.sh',
    '.github/scripts/scaffold-install.sh',
    '.github/scripts/scaffold-update.sh',
    '.github/scripts/setup-adopter-ci.py',
    'docs/distribution/adopter-ci.md',
    'docs/distribution/companion-checks.md',
    'docs/distribution/feedback.md',
    'docs/distribution/source-first-installer.md',
    'docs/known-limitations.md',
    'docs/parity-status.md',
    'docs/product-scope.md',
    'docs/provenance.md',
    'tests/conformance/test_adopter_ci.py',
    'tests/conformance/test_companion_access.py',
    'tests/conformance/test_connector_validation.py',
    'tests/conformance/test_feedback_delivery.py',
    'tests/conformance/test_final_boundary.py',
    'tests/conformance/test_installer.py',
    'tests/conformance/test_installer_bootstrap.py',
    'tests/conformance/test_installer_update.py',
    'tests/conformance/test_product.py',
    'tests/conformance/test_source_first_governance.py',
    'tests/conformance/test_workflow_parity.py',
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_bytes(root, relative):
    """Bounded regular-file read; source records are data, never executable input."""
    root = Path(root)
    pure = PurePosixPath(relative)
    if (pure.is_absolute() or str(pure) != relative or ".." in pure.parts
            or not pure.parts or root.is_symlink()):
        raise ValueError("unsafe release input")
    path = root
    for part in pure.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("unsafe release input")
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_mode & 0o7111
            or before.st_nlink != 1 or before.st_size > 1024 * 1024):
        raise ValueError("unsafe release input")
    data = path.read_bytes()
    after = path.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_nlink,
                          s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    if len(data) > 1024 * 1024 or identity(before) != identity(after):
        raise ValueError("release input changed")
    return data


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate release key")
        result[key] = value
    return result


def read_json(root, path):
    return json.loads(read_bytes(root, path), object_pairs_hook=unique_keys)


def canonical(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def release(digests):
    # Content-derived identifier works on an export without a Git checkout and
    # avoids a commit/lock circular dependency. It is not release acceptance.
    return "sha256:" + digest(canonical(digests))


def generate(root):
    """Derive values from current canonical records, not from checker constants."""
    parity = read_json(root, PARITY)
    values = {}

    def add(name, value, width=64):
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{%d}" % width, value) is None:
            raise ValueError("invalid canonical digest")
        if name in values and values[name] != value:
            raise ValueError("inconsistent canonical digests: " + name)
        values[name] = value

    inventory = read_bytes(root, INVENTORY)
    rows = [line.split("\t") for line in inventory.decode().splitlines()
            if line and not line.startswith("#")]
    if any(len(row) != 3 for row in rows) or len({row[0] for row in rows}) != len(rows):
        raise ValueError("invalid canonical inventory")
    for path, _, value in rows:
        add(PAYLOAD + path, value)
    add(INVENTORY, digest(inventory))
    layout = ("\n".join(sorted("\t".join(row[:2]) for row in rows)) + "\n").encode()
    add("payload-layout", digest(layout))
    add("payload-layout", parity["payload_layout_sha256"])
    for section in ("bootstrap", "explicit_update", "workflow_parity",
                    "frontier_cache", "boundary_repair", "final_boundary"):
        for row in parity[section]["target_files"]:
            add(row["path"], row["sha256"])
    add(ENGINE, parity["explicit_update"]["engine_sha256"])
    fixture = parity["explicit_update"]["fixture_adaptation"]
    if fixture["path"] != FIXTURE:
        raise ValueError("unexpected canonical fixture")
    add(FIXTURE, fixture["target_sha256"])
    add("connector-fixture-blob", fixture["target_blob"], 40)
    for path in RECORDS:
        data = read_bytes(root, path)
        record = json.loads(data, object_pairs_hook=unique_keys)
        add(path, digest(data))
        for row in record["target_files"]:
            add(row["path"], row["sha256"])
        if path.endswith("/feedback-delivery.v1.json"):
            add("feedback-block", record["block_sha256"])
    guide = read_bytes(root, GUIDE)
    if digest(guide) != values[GUIDE]:
        raise ValueError("companion guide differs from canonical record")
    matches = re.findall(r"<!-- BEGIN (companion-[a-z]+) -->\n```bash\n(.*?)\n```\n<!-- END \1 -->",
                         guide.decode(), re.S)
    if len(matches) != len(BLOCKS) or {name for name, _ in matches} != set(BLOCKS):
        raise ValueError("invalid companion blocks")
    for name, block in matches:
        add(name + "-block", digest(block.encode()))
    names = (*FILE_DIGESTS, *RECORDS, "payload-layout", "connector-fixture-blob",
             "feedback-block", *(name + "-block" for name in BLOCKS))
    digests = {name: values[name] for name in names}
    return {"release": release(digests), "digests": digests}


def load(root):
    """Load seals without requiring unrelated product-only fixture inputs."""
    record = read_json(root, LOCK)
    names = {*FILE_DIGESTS, *RECORDS, "payload-layout", "connector-fixture-blob",
             "feedback-block", *(name + "-block" for name in BLOCKS)}
    if not isinstance(record, dict) or set(record) != {"release", "digests"}:
        raise ValueError("invalid release lock fields")
    digests = record["digests"]
    if not isinstance(digests, dict) or set(digests) != names:
        raise ValueError("invalid release lock inventory")
    for name, value in digests.items():
        width = 40 if name == "connector-fixture-blob" else 64
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{%d}" % width, value) is None:
            raise ValueError("invalid release lock digest")
    if record["release"] != release(digests):
        raise ValueError("invalid release lock identifier")
    return digests


def validate_embedded(root, digests):
    """Check standalone pins without executing their source."""
    errors = []
    engine = digests[ENGINE]
    init = read_bytes(root, ".github/scripts/scaffold-init.sh").decode()
    pins = re.findall(r"= ([0-9a-f]{64}) \] \|\| fail 'unreviewed local engine bytes'", init)
    if pins != [engine, engine]:
        errors.append("embedded release pin differs from lock: scaffold-init.sh")
    update = read_bytes(root, ".github/scripts/scaffold-update.sh").decode()
    pairs = re.findall(r"^\s*from:([0-9a-f]{64})\|to:([0-9a-f]{64})\) ;;$", update, re.M)
    if pairs != [(engine, engine)]:
        errors.append("embedded release pin differs from lock: scaffold-update.sh")
    tree = ast.parse(read_bytes(root, ".github/distribution/adopter-ci/check-adopter-ci.py"))
    for name, path in (
        ("METADATA_SHA256", ".github/distribution/adopter-ci/task-ritual.yml"),
        ("RITUAL_SHA256", PAYLOAD + ".github/scripts/check-task-ritual.sh"),
        ("GATE_WORKFLOW_SHA256", PAYLOAD + ".github/workflows/kit-gate.yml"),
        ("GATE_SENSOR_SHA256", PAYLOAD + ".github/scripts/check-kit-gate.py"),
    ):
        assignments = [node.value for node in tree.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
        if (len(assignments) != 1 or not isinstance(assignments[0], ast.Constant)
                or assignments[0].value != digests[path]):
            errors.append("embedded release pin differs from lock: check-adopter-ci.py " + name)
    return errors


def validate(root):
    try:
        digests = load(root)
        errors = []
        if read_bytes(root, LOCK) != canonical(generate(root)):
            errors.append("release lock is stale; run python3 -I .github/scripts/release-lock.py --write")
        return errors + validate_embedded(root, digests)
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError, SyntaxError):
        return ["release lock or canonical inputs missing, unsafe or malformed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--write", action="store_true", help="regenerate only the lock from reviewed canonical records")
    args = parser.parse_args()
    if args.write:
        try:
            data = canonical(generate(args.root))
            target = args.root / LOCK
            # Do not follow a replacement symlink or reuse an unsafe file.
            if target.exists() or target.is_symlink():
                read_bytes(args.root, LOCK)
            target.write_bytes(data)
        except (OSError, ValueError, UnicodeError, KeyError, TypeError, AttributeError):
            print("ERROR: cannot generate release lock from canonical inputs")
            return 1
        print("Generated " + LOCK)
        return 0
    errors = validate(args.root)
    for error in errors:
        print("ERROR: " + error)
    if errors:
        return 1
    print("Release lock: canonical records and standalone embedded pins agree.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
