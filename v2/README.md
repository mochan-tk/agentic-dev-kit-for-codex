# Git-native kit CLI (M2)

## Work record

Objective: ship the five-command Python CLI beside v1, under the M2 build
specification and the 2026-12-09 adjudication. Owned paths are `v2/kit.py`,
this document, and `tests/v2/`; one implementation writer owns these paths.
Acceptance requires the two original installer transitions through the CLI,
exact comparison excluding only the separately asserted lock/attributes,
behavioral safety/signing/attribute tests, both product checkers, and a full
base/candidate CI conformance comparison on clean exports. Verification uses
branch-local scratch. Risks are Git configuration/attribute precedence,
concurrent changes, and unavailable signing agents; missing evidence is not
success. No v1 changes, installation cut-over, publishing, or merge is in scope.

## Model and prerequisites

Run Python 3 (standard library only) and Git from an adopter's existing,
non-bare SHA-1 Git repository with a committed HEAD. This experimental CLI
reads a reviewed local release directory and its M1 release lock. It validates
the lock's content-derived ID, the sealed payload inventory/layout, and every
payload SHA-256. These consistency checks do not authenticate a publisher.
No release code is executed. The v1 entrypoints and payload remain unchanged.

`apply` builds Git objects using `hash-object --no-filters`, a private index,
`write-tree`, and `commit-tree`. A create-only ref update publishes one proposal
commit parented by the observed HEAD. It does not modify HEAD, the real index,
or working-tree payload files. Unrelated staged, dirty, and untracked files
are preserved; affected payload/lock/attribute paths must agree with HEAD in
both the index and working tree. Symlinks, executable payload files, unsafe
paths, and inherited Git repository/index/object overrides refuse.

Planning uses disposable object storage and a private index inside the Git
administration directory. Verification also uses a private index. Neither
writes payload files or publishes refs. Failed application can leave
unreferenced Git objects; ordinary Git garbage collection handles them.

The committed `.agentic/kit.lock.json` has schema `kit-lock/v1`, canonical
`release`, fixed `origin` (`agentic-dev-kit-for-codex`), and a `paths` map.
Each entry records:

- `class`: `engine` or `seed`; v1 `tuned`, `instance`, and `seed` become `seed`.
- `release_sha256`: the target source digest from the release-lock-bound
  inventory (also checked against a named payload digest wherever present).
- `blob`: the SHA-1 Git blob ID of the actual proposal bytes.

The two digests serve different purposes: preserved seeds and the appended
`.gitattributes` may differ from source bytes. `verify` compares HEAD with
`blob`; release equivalence checks compare source values with
`release_sha256`. The lock is written only inside an `apply` proposal.

Existing seed content is kept, with its actual blob recorded. Engine drift
from the committed lock refuses. Paths absent from the target are retired
only if still equal to their locked bytes; modified retired seeds are retained
and removed from the lock. Modified retired engines refuse. The root
`.gitattributes` is retained for protection even if retired from the payload.
Converting a customized seed to an engine refuses.

Without an adopter lock, HEAD must exactly match every payload path of the
supplied release. This bounded recognition allows a same-release proposal
that establishes the lock and protection. Unknown/partial/older installations
refuse `KIT-ADOPTION-REQUIRED`; the legacy-known-release registry and `adopt`
command are deferred to M4. There is no fresh installation command in M2.

## Commands

Invoke the reviewed script by its path, inside the adopter repository:

```sh
python3 /path/to/kit/v2/kit.py plan \
  --release-lock /path/to/release/.github/distribution/release-lock.v1.json \
  --release-dir /path/to/release --json
python3 /path/to/kit/v2/kit.py apply \
  --release-lock /path/to/release/.github/distribution/release-lock.v1.json \
  --release-dir /path/to/release --json
python3 /path/to/kit/v2/kit.py verify --json
python3 /path/to/kit/v2/kit.py status --json
python3 /path/to/kit/v2/kit.py abort --release 'sha256:<64 lowercase hex>' --json
```

- `plan` reports add/upgrade/retire/keep actions based on HEAD and the locks,
  checks hypothetical attribute protection, and tests required signing.
- `apply` recomputes its plan, checks affected disk/index paths, constructs the
  proposal, then rechecks inputs before create-only publication. A second
  application to the same existing proposal ref refuses.
- `verify` checks HEAD blobs and effective text protection, including current
  working-tree attribute overrides. Seed drift is reported too; a subsequent
  reviewed proposal may preserve those seed bytes and record their new blobs.
- `status` reports the current release, proposal refs, signing configuration,
  and **Tier A only**. A configured key is not a claim of usability; plan/apply
  test required signing. M2 has no independent gate or Tier B qualification.
- `abort` deletes an unlanded proposal ref with an expected-object guard.
  Checked-out proposal branches and proposals already reachable from HEAD
  refuse. This is pre-landing undo, not a rollback command.

The sole canonical release-ID format is `sha256:<64 lowercase hex>`. The
single ref mapping replaces its colon with a hyphen:
`refs/heads/kit/sha256-<64 lowercase hex>`. Locks and `abort --release` use
only the canonical ID; the hyphen form is a ref segment, not another ID form.

With `--json`, commands emit one `kit-result/v1` object with `command`,
`status`, `code`, per-path `items`, `recovery_action`, and `next`. Exit codes
are 0 success, 1 verification failure, 2 refusal, and 3 human intervention
needed. Signing refusals use exit 2 with `escalate_human` as required by the
plan contract. Errors name the responsible path or setting.

## Landing and undo

Review the returned proposal ref using ordinary Git. Merge locally or push
that proposal branch for the adopter's usual PR process. The CLI does not
push, merge, install hooks, configure permissions, or change rulesets.

```sh
git diff HEAD refs/heads/kit/sha256-<digest>
git merge --ff-only refs/heads/kit/sha256-<digest>
# After landing, undo the proposal's changes with ordinary Git:
git revert <proposal-commit>
```

Git can refuse landing when intervening edits conflict. Resolve that through
normal review; do not bypass it. Unrelated dirty/staged changes can survive a
fast-forward landing. A revert of the proposal commit restores its previous
payload and metadata tree, subject to Git's ordinary conflict handling.

## Attributes and signing

Every payload path must effectively have `text` unset (`-text`). The proposal
preserves all original root `.gitattributes` bytes and appends literal,
rooted, per-path entries, including `.gitattributes` itself and the adopter lock
`.agentic/kit.lock.json`. Protecting the lock prevents line-ending conversion
from creating disk divergence on the next update. Only an identical
trailing protection block is reused. Git evaluates the hypothetical tree
with its own attribute engine. Root entries override global attributes,
including `core.attributesFile`; nearer directory attributes and
`$GIT_DIR/info/attributes` can win and cause a path/source-specific refusal.
Affected nested attribute controls must also agree with HEAD at application.
`verify` checks committed and current working-tree attribute protection.

With `commit.gpgsign=true`, plan tests a real signed commit in disposable
object storage, and apply uses explicit `commit-tree -S` with Git's configured
`user.signingkey` and signing backend. Failure refuses
`KIT-SIGNING-UNAVAILABLE`, with no unsigned fallback. When signing is not
required, proposals are unsigned and status/apply JSON say so. Configure a
usable signing key before retrying; the CLI never generates one for adopters.

## Limits and contributor verification

Linux is the local test platform. macOS, native Windows/Git Bash, and GitHub
signed-commit ruleset interaction are **UNVERIFIED**. Other checkout filters
and encodings are outside the spike's measured `-text` guarantee. M3's
base-SHA gate, M4 adoption/cut-over, and M5 release signing are out of scope.
There is no repository-wide concurrency lock: input rechecks detect observed
divergence, but an external writer can still race the last check. Landing
requires normal Git review of current state.

Run v2 tests separately; the unchanged v1 CI discovery intentionally does not
pick up `tests/v2`:

```sh
mkdir -p .m2-build-scratch/v2-tmp
TMPDIR="$PWD/.m2-build-scratch/v2-tmp" \
  python3 -I -m unittest discover -s tests/v2 -p 'test_*.py' -v
```

Tests use disposable repositories, real Git plumbing, and real v1 fixture
helpers. The two equivalence tests compare every recursive path/blob pair
except `.agentic/kit.lock.json` and `.gitattributes`, then separately assert
the target source digests, actual proposal blobs, and preserved attributes.
Signing/autocrlf tests include behavioral controls delivered with supported
`git -c` settings because some hosts quarantine repository-local config.
The with-key signing test uses a real GnuPG key and explicitly skips with the
observed reason if the host cannot run its agent; that skip is not a pass.
Scratch stays under the workspace and is excluded from release fixtures.
